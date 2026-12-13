"""Contrato público del módulo ingesta (issue 15).

Las funciones leen CSV y XLSX de verdad (`analisis`), proponen el mapeo por reglas (el modelo de
lenguaje queda apagado mientras no haya llave, #11), validan fila por fila y guardan en
`registro_ayuda` por el repositorio, por partes y sin duplicar al repetir (`trabajador`, `guardado`).
La IA propone y una persona confirma: nada se guarda hasta que una persona de la entidad confirma.

Sigue marcado `# SIMULADO: lo reemplaza el issue #15` lo que todavía depende de algo que no existe:
el resumen de cada importación vive en la memoria del proceso (`nucleo/simulacion.py`, ver `resumen.py`)
porque las tablas `importacion` y `parte_importacion` las pide el carril 1 por el issue 03. Los registros
sí son reales: pasan por el repositorio, con RLS, anulación y auditoría. El resumen solo lo leen las
personas de la entidad y ningún motivo repite el contenido de una celda.

Queda fuera de este corte, con su motivo:
- CA-5 (fila original conservada) y CL-7 (conservar la columna sin usar): dependen de la decisión B1.
  PENDIENTE-REVISION B1: no se guarda la fila de origen ni copia alguna de la fila original.
- CA-12 (responder de inmediato y procesar en un trabajador): no hay proceso trabajador ni cola; el
  archivo se procesa por partes dentro de la misma petición y el resumen dice qué modo le tocaría.
- CA-14 (límite de costo) y CA-18 (aviso de proveedor): dependen de la llave del proveedor (#11); el
  contrato ya pasa el modelo y el control de costo a `analisis`, pero hoy no hay ninguno.
- CA-17 (recalcular el puntaje) lo hace puntaje al recibir `ImportacionGuardada`.
- CA-20 (asignar zona) depende de la tabla de zonas del observatorio (#20) y de latitud y longitud.
- CL-13 (volver a importar un archivo ya importado): se avisa en la vista previa y guardarlo otra vez con
  otro nombre exige `confirmar_repeticion`; con el mismo nombre repetir no duplica (CA-13). Queda parcial
  porque la comparación usa la suma del archivo en la memoria del proceso, no la tabla `importacion`.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import PureWindowsPath
from typing import Any
from uuid import UUID

from ...nucleo import eventos
from ...nucleo.datos.protocolo import (
    Conflicto,
    Fila,
    NoEncontrado,
    Prohibido,
    RegistroAnulado,
    Sesion,
    ValorInvalido,
)
from ..identidad import contrato as identidad
from . import guardado
from . import resumen as resumenes
from .analisis import (
    ESTADO_PAUSADA_POR_COSTO,
    ESTADO_REQUIERE_ENCABEZADO,
    ESTADO_REQUIERE_HOJA,
    ESTADO_REQUIERE_RESOLVER_MAPEO,
    Preparacion,
    ResultadoDeAnalisis,
    analizar_archivo,
    preparar_importacion,
)
from .guardado import AlmacenDeRegistros
from .limites import MAX_FILAS, ArchivoInvalido
from .mapeo import CAMPOS_DESTINO, PropuestaDeMapeo
from .modelo import ControlDeCosto, ModeloDeExtraccion, aviso_de_proveedor
from .resumen import ESTADO_CONFIRMADA, ESTADO_DESCARTADA, ESTADO_SUBIDA
from .trabajador import modo_de_proceso, procesar_importacion
from .validacion import (
    CERTEZA_MAXIMA,
    ESTADO_EXCLUIDA,
    ESTADO_LISTA,
    ESTADO_POR_REVISAR,
    InformeDeCalidad,
    validar_certeza,
)

# --- CONSTANTS ------------------------------------------------------------

ISSUE = 15

CERTEZA_MAXIMA_DE_FUENTE = CERTEZA_MAXIMA  # ADR 0007: una entrega confirmada siempre pesa más que una histórica
ACCION_SUBIR = "importacion.subir"
ACCION_GUARDAR = "importacion.guardar"
ACCION_DESCARTAR = "importacion.descartar"
ENTIDAD_AUDITADA = "importacion"
ESTADOS_QUE_NO_REGISTRAN_SUBIDA = (ESTADO_REQUIERE_HOJA, ESTADO_REQUIERE_ENCABEZADO)
ZONA_HORARIA_DE_BOGOTA = timezone(timedelta(hours=-5))
SIN_ORGANIZACION = "sin-organizacion"
MAX_CARACTERES_NOMBRE = 255
MENSAJE_SIN_PERMISO = "Solo las entidades importan archivos."
MENSAJE_SIN_FILAS_LISTAS = "Ninguna fila está lista para guardar: corrija el archivo o el mapeo y vuelva a cargarlo."
MENSAJE_YA_IMPORTADO = "Este archivo ya fue importado el {fecha}. ¿Desea importarlo de nuevo?"
MENSAJE_OTRA_DECISION = (
    "Este archivo ya se guardó con otro mapeo o con otra certeza; descártelo con su motivo y vuelva a cargarlo."
)
MENSAJE_REPETIDO_SIN_CONFIRMAR = (
    "Este archivo ya fue importado el {fecha}; para guardarlo otra vez confirme la repetición."
)
MENSAJE_MOTIVO_OBLIGATORIO = "Descartar una importación exige un motivo."
MENSAJE_MAPEO_INVALIDO = "El mapeo debe indicar, para cada columna, su número y el campo de TRAZA o nada."
MENSAJE_HOJA = "El libro tiene varias hojas; elija la que importa: {hojas}."
MENSAJE_CON_VINCULOS = "La importación tiene registros ya vinculados a beneficiarios; no se descarta desde aquí."
MENSAJES_DE_ESTADO = {
    ESTADO_REQUIERE_ENCABEZADO: "La primera fila parece traer datos; indique si es el encabezado antes de importar.",
    ESTADO_REQUIERE_RESOLVER_MAPEO: "Dos columnas apuntan al mismo campo de TRAZA; resuélvalo antes de guardar.",
    ESTADO_PAUSADA_POR_COSTO: "Se alcanzó el límite de costo de IA; retome con un límite mayor o solo con reglas.",
}


# --- HELPERS --------------------------------------------------------------

# AI assistance for the mapping: the model and its cost control, or (None, None) while there is no key (#11).
def _asistencia_de_ia() -> tuple[ModeloDeExtraccion | None, ControlDeCosto | None]:
    # PENDIENTE-REVISION: #11 trae la llave del proveedor y el límite de costo por importación (CA-14).
    return None, None


# The organization of a person who may import, or Prohibido (CL-11).
def _exigir_operador(sesion: Sesion) -> UUID:
    claims = sesion.claims
    if not claims.opera_su_organizacion or claims.organizacion_id is None:
        raise Prohibido(MENSAJE_SIN_PERMISO)
    return claims.organizacion_id


# The organization of the session, or a value that matches no summary when there is none.
def _organizacion_de(sesion: Sesion) -> UUID | str:
    organizacion = sesion.claims.organizacion_id
    return organizacion if organizacion is not None else SIN_ORGANIZACION


# Turns the person's mapping edits ({column: field or None}, keys maybe text) into the analysis format.
def _ediciones_de_mapeo(mapeo: dict[Any, str | None] | None) -> dict[int, str | None] | None:
    if mapeo is None:
        return None
    if not isinstance(mapeo, dict):
        raise ValorInvalido(MENSAJE_MAPEO_INVALIDO)
    ediciones: dict[int, str | None] = {}
    for columna, campo in mapeo.items():
        try:
            numero = int(columna)
        except (TypeError, ValueError):
            raise ValorInvalido(MENSAJE_MAPEO_INVALIDO) from None
        if campo is not None and not isinstance(campo, str):
            raise ValorInvalido(MENSAJE_MAPEO_INVALIDO)
        ediciones[numero] = campo
    return ediciones


# File name without folders and cut at 255 characters, for the record's source and the import id.
def _nombre_limpio(nombre_archivo: str) -> str:
    return PureWindowsPath(str(nombre_archivo or "")).name[:MAX_CARACTERES_NOMBRE]


# SHA-256 of the file, to recognize the same file uploaded again (CL-13).
def _suma_de_verificacion(contenido: bytes) -> str:
    return hashlib.sha256(contenido).hexdigest()


# Extension of the file without the dot, once the analysis accepted it.
def _formato(nombre_archivo: str) -> str:
    return PureWindowsPath(str(nombre_archivo or "")).suffix.lower().lstrip(".")


# Analysis of the file with the person's choices; a bad file or value becomes ValorInvalido (422).
def _analizar(
    nombre_archivo: str, contenido: bytes, *, certeza_fuente: float, hoja: str | None,
    primera_fila_es_encabezado: bool | None, mapeo: dict[Any, str | None] | None,
) -> ResultadoDeAnalisis:
    modelo, control = _asistencia_de_ia()
    try:
        return analizar_archivo(
            nombre_archivo, contenido, certeza_fuente=certeza_fuente, hoja=hoja or None,
            primera_fila_es_encabezado=primera_fila_es_encabezado, ediciones_de_mapeo=_ediciones_de_mapeo(mapeo),
            modelo=modelo, control_de_costo=control,
        )
    except (ArchivoInvalido, ValueError) as error:
        raise ValorInvalido(str(error)) from error


# Reads the file and settles header and mapping, without normalizing rows; errors become ValorInvalido.
def _preparar(
    nombre_archivo: str, contenido: bytes, *, certeza_fuente: float, hoja: str | None,
    primera_fila_es_encabezado: bool | None, mapeo: dict[Any, str | None] | None,
) -> Preparacion:
    modelo, control = _asistencia_de_ia()
    try:
        return preparar_importacion(
            nombre_archivo, contenido, certeza_fuente=certeza_fuente, hoja=hoja or None,
            primera_fila_es_encabezado=primera_fila_es_encabezado, ediciones_de_mapeo=_ediciones_de_mapeo(mapeo),
            modelo=modelo, control_de_costo=control,
        )
    except (ArchivoInvalido, ValueError) as error:
        raise ValorInvalido(str(error)) from error


# Instant used in the summary, always in UTC.
def _ahora() -> datetime:
    return datetime.now(timezone.utc)


# Date as dd/mm/aaaa in Bogotá time, for messages to the person.
def _fecha_para_mostrar(instante: str) -> str:
    return datetime.fromisoformat(instante).astimezone(ZONA_HORARIA_DE_BOGOTA).strftime("%d/%m/%Y")


# Id of the person acting, as text, or None for a session without a person.
def _usuario_de(sesion: Sesion) -> str | None:
    usuario = sesion.claims.usuario_id
    return None if usuario is None else str(usuario)


# The (column, field) pairs of a mapping: what the person decided, not who proposed it.
def _decision_de_mapeo(mapeo: list[dict[str, Any]]) -> frozenset[tuple[Any, Any]]:
    return frozenset((asignacion["columna"], asignacion["campo"]) for asignacion in mapeo)


# The mapping as the review screen shows it: column, field, certainty and who decided.
def _mapeo_para_pantalla(propuesta: PropuestaDeMapeo | None) -> list[dict[str, Any]]:
    if propuesta is None:
        return []
    return [
        {"columna": a.columna, "encabezado": a.encabezado, "campo": a.campo, "certeza": round(a.certeza, 2), "origen": a.origen}
        for a in propuesta.asignaciones
    ]


# Counts of ready, to-review and excluded rows, or None when the rows were not validated yet.
def _conteos(informe: InformeDeCalidad | None) -> dict[str, int | None]:
    if informe is None:
        return {"listas": None, "por_revisar": None, "excluidas": None}
    return {
        "listas": informe.contar(ESTADO_LISTA),
        "por_revisar": informe.contar(ESTADO_POR_REVISAR),
        "excluidas": informe.contar(ESTADO_EXCLUIDA),
    }


# Rows that will not be saved, with their reasons and no cell values, and how many were left out of the list.
def _filas_con_problemas(informe: InformeDeCalidad | None) -> tuple[list[dict[str, Any]], int]:
    if informe is None:
        return [], 0
    todas = [
        guardado.FilaConMotivo(f.fila.indice, f.estado, tuple(f.motivos)).a_dict()
        for f in informe.filas
        if f.estado != ESTADO_LISTA
    ]
    visibles = todas[: guardado.MAX_FILAS_CON_MOTIVO]
    return visibles, len(todas) - len(visibles)


# Required TRAZA fields that no column is assigned to.
def _obligatorios_sin_columna(propuesta: PropuestaDeMapeo | None) -> list[str]:
    if propuesta is None:
        return []
    asignados = {a.campo for a in propuesta.asignaciones if a.campo}
    return [campo.nombre for campo in CAMPOS_DESTINO if campo.obligatorio and campo.nombre not in asignados]


# Summary of a file that was uploaded and not saved yet (it holds counts, never cell values).
def _resumen_de_subida(
    sesion: Sesion, organizacion_id: UUID, importacion_id: UUID, nombre: str, nombre_archivo: str, hoja: str | None,
    suma: str, filas_leidas: int, conteos: dict[str, int | None],
) -> dict[str, Any]:
    return {
        "importacion_id": str(importacion_id),
        "organizacion_id": str(organizacion_id),
        "suma_de_verificacion": suma,
        "estado": ESTADO_SUBIDA,
        "archivo": nombre,
        "formato": _formato(nombre_archivo),
        "hoja": hoja,
        "cargado_por": _usuario_de(sesion),
        "cargado_en": _ahora().isoformat(),
        "filas_leidas": filas_leidas,
        "filas_listas": conteos["listas"],
        "filas_por_revisar": conteos["por_revisar"],
        "filas_excluidas": conteos["excluidas"],
    }


# Audits the upload with the counts (CA-15); `conteos` holds None when the rows were not validated.
def _auditar_subida(
    sesion: Sesion, importacion_id: UUID, nombre: str, filas_leidas: int, conteos: dict[str, int | None]
) -> None:
    sesion.repo("ingesta").auditar(
        ACCION_SUBIR, ENTIDAD_AUDITADA, importacion_id, {"archivo": nombre, "leidas": filas_leidas, **conteos}
    )


# --- MAIN -----------------------------------------------------------------

# SIMULADO: lo reemplaza el issue #15
def previsualizar_importacion(
    sesion: Sesion, *, nombre_archivo: str, contenido: bytes, hoja: str | None = None,
    primera_fila_es_encabezado: bool | None = None, mapeo: dict[Any, str | None] | None = None,
) -> dict[str, Any]:
    """Pasos 1 a 6 del flujo B con las decisiones de la persona, sin guardar ningún registro (CA-4).

    `estado` dice si el archivo está listo o qué falta decidir: la hoja (varias), si la primera fila es
    el encabezado, o dos columnas sobre un mismo campo. `mapeo` cambia columnas: {columna: campo o None}.
    No devuelve documentos, nombres ni teléfonos: solo la forma de las celdas (dígitos como 9, letras
    como a o A). Subir un archivo legible queda en la auditoría una sola vez (CA-15).
    """
    organizacion = _exigir_operador(sesion)
    resultado = _analizar(
        nombre_archivo, contenido, certeza_fuente=CERTEZA_MAXIMA_DE_FUENTE, hoja=hoja,
        primera_fila_es_encabezado=primera_fila_es_encabezado, mapeo=mapeo,
    )
    nombre = _nombre_limpio(nombre_archivo)
    suma = _suma_de_verificacion(contenido)
    importacion_id, existente = resumenes.importacion_vigente(sesion, organizacion, nombre, suma, resultado.hoja)
    conteos = _conteos(resultado.informe)
    # 1. A file that is still waiting for a sheet or a header is not an import yet: nothing is recorded.
    if resultado.estado in ESTADOS_QUE_NO_REGISTRAN_SUBIDA:
        existente = None
    elif existente is None:
        # 2. The audit goes first and the summary last: if the audit fails, no summary is left behind.
        _auditar_subida(sesion, importacion_id, nombre, resultado.filas_leidas, conteos)
        existente = _resumen_de_subida(
            sesion, organizacion, importacion_id, nombre, nombre_archivo, resultado.hoja, suma, resultado.filas_leidas, conteos
        )
        resumenes.publicar(sesion, importacion_id, existente)
    previa = resumenes.confirmada_con_la_misma_suma(sesion, organizacion, suma, resultado.hoja)
    con_problemas, omitidas = _filas_con_problemas(resultado.informe)
    propuesta = resultado.propuesta
    return {
        "importacion_id": str(importacion_id),
        "estado": resultado.estado,
        "estado_de_la_importacion": None if existente is None else existente["estado"],
        "formato": _formato(nombre_archivo),
        "hojas": resultado.hojas,
        "hoja": resultado.hoja,
        "filas_de_titulo": resultado.filas_de_titulo,
        "encabezados": resultado.encabezados,
        "mapeo": _mapeo_para_pantalla(propuesta),
        "origen_del_mapeo": resultado.origen_del_mapeo,
        "sin_mapear": [a.encabezado for a in propuesta.columnas_sin_mapear] if propuesta else [],
        "conflictos": propuesta.conflictos if propuesta else {},
        "obligatorios_sin_columna": _obligatorios_sin_columna(propuesta),
        "forma_de_celdas": resultado.formas_de_muestra,
        "filas_leidas": resultado.filas_leidas,
        "filas_listas": conteos["listas"],
        "filas_validas": conteos["listas"],
        "filas_por_revisar": conteos["por_revisar"],
        "filas_excluidas": conteos["excluidas"],
        "filas_con_problemas": con_problemas,
        "problemas_omitidos": omitidas,
        "modo": modo_de_proceso(resultado.filas_leidas),
        "certeza_maxima": CERTEZA_MAXIMA_DE_FUENTE,
        "aviso": resultado.aviso,
        "aviso_de_proveedor": aviso_de_proveedor(_asistencia_de_ia()[0]),
        "aviso_archivo_repetido": (
            None if previa is None else MENSAJE_YA_IMPORTADO.format(fecha=_fecha_para_mostrar(previa["confirmado_en"]))
        ),
    }


# SIMULADO: lo reemplaza el issue #15
def previsualizar_archivo(sesion: Sesion, *, nombre_archivo: str, contenido: bytes) -> dict[str, Any]:
    """Pasos 1 a 6 del flujo B sin guardar nada: formato, encabezados, mapeo propuesto y validación.

    Es `previsualizar_importacion` con las decisiones por defecto: hoja única, encabezado detectado y
    mapeo por reglas. Devuelve la forma de las primeras celdas y las filas con problemas con su motivo,
    nunca documentos, nombres ni teléfonos.
    """
    return previsualizar_importacion(sesion, nombre_archivo=nombre_archivo, contenido=contenido)


# SIMULADO: lo reemplaza el issue #15
def confirmar_importacion(
    sesion: Sesion, *, nombre_archivo: str, contenido: bytes, certeza_fuente: float, hoja: str | None = None,
    primera_fila_es_encabezado: bool | None = None, mapeo: dict[Any, str | None] | None = None,
    confirmar_repeticion: bool = False,
) -> UUID:
    """Una persona de la entidad confirma la importación: guarda las filas listas y devuelve su id.

    Guarda con el mapeo que la persona dejó (el editado, no el propuesto: CA-2). Solo las filas listas
    pasan a `registro_ayuda`; las por revisar y las excluidas quedan contadas en el resumen con su motivo
    (CA-3). Si falta decidir la hoja, el encabezado o un mapeo en conflicto, o la certeza no es un número
    de 0 a 1, no se guarda nada (CA-4, CL-12, CL-14). Repetir la confirmación con las mismas decisiones no
    duplica registros (CA-13); repetirla con otro mapeo u otra certeza es un conflicto: se descarta y se
    vuelve a cargar. El mismo contenido con otro nombre exige `confirmar_repeticion` (CL-13). Tras un
    descarte, el mismo archivo se importa de nuevo como una importación nueva. La certeza de la fuente se
    topa en 0,90. Deja en la auditoría la subida (si no hubo vista previa), los conteos de filas listas,
    por revisar y excluidas (CA-15) y publica `ImportacionGuardada` en la misma transacción.
    """
    organizacion = _exigir_operador(sesion)
    # 1. The certainty is mandatory and has no default: a missing or out-of-range value stops everything.
    try:
        certeza = validar_certeza(certeza_fuente)
    except ValueError as error:
        raise ValorInvalido(str(error)) from error
    preparacion = _preparar(
        nombre_archivo, contenido, certeza_fuente=certeza_fuente, hoja=hoja,
        primera_fila_es_encabezado=primera_fila_es_encabezado, mapeo=mapeo,
    )
    resultado = preparacion.resultado
    # 2. Whatever is still undecided blocks the import, and nothing is saved (CA-4).
    if resultado.estado == ESTADO_REQUIERE_HOJA:
        raise ValorInvalido(MENSAJE_HOJA.format(hojas=", ".join(resultado.hojas)))
    if not preparacion.lista_para_procesar or resultado.propuesta is None:
        raise ValorInvalido(MENSAJES_DE_ESTADO[resultado.estado])
    nombre = _nombre_limpio(nombre_archivo)
    suma = _suma_de_verificacion(contenido)
    importacion_id, anterior = resumenes.importacion_vigente(sesion, organizacion, nombre, suma, resultado.hoja)
    mapeo_decidido = _mapeo_para_pantalla(resultado.propuesta)
    # 3. The same import again only repeats what was decided; another mapping or certainty would leave records
    #    saved with one decision and a summary of another. The same content under another name needs a yes (CL-13).
    if anterior is not None and anterior["estado"] == ESTADO_CONFIRMADA:
        if (
            _decision_de_mapeo(anterior["mapeo"]) != _decision_de_mapeo(mapeo_decidido)
            or anterior["certeza_de_la_fuente"] != certeza
        ):
            raise Conflicto(MENSAJE_OTRA_DECISION)
    else:
        previa = resumenes.confirmada_con_la_misma_suma(sesion, organizacion, suma, resultado.hoja)
        if previa is not None and not confirmar_repeticion:
            raise Conflicto(MENSAJE_REPETIDO_SIN_CONFIRMAR.format(fecha=_fecha_para_mostrar(previa["confirmado_en"])))
    repo = sesion.repo("ingesta")
    # 4. Without a preview the upload is audited now, with the counts it can give (CA-15).
    subida = anterior
    if anterior is None:
        conteos_sin_validar = _conteos(None)
        _auditar_subida(sesion, importacion_id, nombre, len(preparacion.registros), conteos_sin_validar)
        subida = _resumen_de_subida(
            sesion, organizacion, importacion_id, nombre, nombre_archivo, resultado.hoja, suma,
            len(preparacion.registros), conteos_sin_validar,
        )
    # 5. The rows go by parts through the repository; ids derived from the import make a retry harmless.
    almacen = AlmacenDeRegistros(repo, importacion_id, nombre)
    avance = procesar_importacion(
        importacion_id, preparacion.registros, resultado.propuesta, certeza_fuente, almacen,
        filas_con_formula=preparacion.filas_con_formula,
    )
    if almacen.listas == 0:
        raise ValorInvalido(MENSAJE_SIN_FILAS_LISTAS)
    # 6. The summary keeps counts and reasons, never cell values.
    ahora = _ahora().isoformat()
    con_problemas = almacen.por_revisar + almacen.excluidas
    resumen: dict[str, Any] = {
        "importacion_id": str(importacion_id),
        "organizacion_id": str(organizacion),
        "suma_de_verificacion": suma,
        "estado": ESTADO_CONFIRMADA,
        "archivo": nombre,
        "formato": _formato(nombre_archivo),
        "hoja": resultado.hoja,
        "cargado_por": subida["cargado_por"] if subida else _usuario_de(sesion),
        "cargado_en": subida["cargado_en"] if subida else ahora,
        "confirmado_por": _usuario_de(sesion),
        "confirmado_en": ahora,
        "mapeo": mapeo_decidido,
        "origen_del_mapeo": resultado.origen_del_mapeo,
        "certeza_de_la_fuente": certeza,
        "modo": modo_de_proceso(len(preparacion.registros)),
        "avance": avance.a_dict(),
        "filas_de_titulo": resultado.filas_de_titulo,
        "filas_leidas": len(preparacion.registros),
        "filas_listas": almacen.listas,
        "filas_por_revisar": almacen.por_revisar,
        "filas_excluidas": almacen.excluidas,
        "guardadas": almacen.guardadas,
        "ya_existian": almacen.ya_existian,
        "con_problemas": con_problemas,
        "filas_con_problemas": [fila.a_dict() for fila in almacen.con_motivo],
        "problemas_omitidos": almacen.omitidas_con_motivo,
        resumenes.CLAVE_TESTIGO: almacen.registro_testigo,
    }
    repo.auditar(
        ACCION_GUARDAR, ENTIDAD_AUDITADA, importacion_id,
        {
            "archivo": nombre, "leidas": len(preparacion.registros), "listas": almacen.listas,
            "por_revisar": almacen.por_revisar, "excluidas": almacen.excluidas, "guardadas": almacen.guardadas,
            "ya_existian": almacen.ya_existian, "con_problemas": con_problemas,
        },
    )
    eventos.publicar(eventos.ImportacionGuardada(importacion_id=importacion_id, organizacion_id=organizacion), sesion)
    # 7. The summary is stored last: a failing event handler rolls the transaction back and leaves no summary.
    if anterior is None and subida is not None:
        # The upload born with this save is backed by the same witness: if the transaction rolls back, both go.
        subida[resumenes.CLAVE_TESTIGO] = almacen.registro_testigo
        resumenes.publicar(sesion, importacion_id, subida)
    resumenes.publicar(sesion, importacion_id, resumen)
    return importacion_id


# SIMULADO: lo reemplaza el issue #15
def importar_archivo(
    sesion: Sesion, *, nombre_archivo: str, contenido: bytes, certeza_fuente: float
) -> UUID:
    """Importa un CSV o XLSX de una entidad y devuelve el id de la importación.

    Es `confirmar_importacion` con las decisiones por defecto: encabezado detectado y mapeo por reglas
    (con varias hojas hay que elegir una: use `confirmar_importacion`). La IA recibe solo encabezados y
    formas de celda, nunca documento, nombre ni teléfono. Publica `ImportacionGuardada` en la misma
    transacción.

    Guarda solo las filas listas (las demás quedan en `resumen_importacion` con su motivo) y no vincula
    nada: una coincidencia con el padrón la propone conciliación y la confirma una persona (regla 1). El
    id de la importación nace del contenido, así que repetirla no duplica registros. La certeza de la
    fuente se topa en 0,90. Repetir el archivo con otro mapeo, o el mismo contenido con otro nombre, es un
    conflicto: para eso está `confirmar_importacion`.
    """
    return confirmar_importacion(
        sesion, nombre_archivo=nombre_archivo, contenido=contenido, certeza_fuente=certeza_fuente
    )


# SIMULADO: lo reemplaza el issue #15
def descartar_importacion(sesion: Sesion, importacion_id: UUID, motivo: str) -> dict[str, Any]:
    """Una persona de la entidad descarta una importación subida o ya guardada.

    Si estaba guardada, anula sus registros con el motivo (nada se borra); si solo estaba subida, no
    había nada guardado y solo se anota. Un registro ya vinculado a un beneficiario no se anula desde
    aquí: es un conflicto. Repetir el descarte devuelve el resumen sin cambiar nada. Deja en la
    auditoría cuántos registros se anularon (CA-15). El mismo archivo puede importarse de nuevo, con
    otro mapeo si hace falta, como una importación nueva.
    """
    organizacion = _exigir_operador(sesion)
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValorInvalido(MENSAJE_MOTIVO_OBLIGATORIO)
    resumen = resumenes.vigente(sesion, organizacion, importacion_id)
    if resumen is None:
        raise NoEncontrado("La importación no existe o la sesión no puede verla.")
    if resumen["estado"] == ESTADO_DESCARTADA:
        return resumenes.publico(resumen)
    repo = sesion.repo("ingesta")
    registros = registros_de_importacion(sesion, importacion_id)
    # 1. A record already linked to a beneficiary is conciliation's business: refuse before touching anything.
    if any(registro["beneficiario_id"] is not None for registro in registros):
        raise Conflicto(MENSAJE_CON_VINCULOS)
    for registro in registros:
        repo.anular("registro_ayuda", registro["id"], f"Importación descartada: {motivo}")
    resumen.update(
        estado=ESTADO_DESCARTADA, descartado_en=_ahora().isoformat(), descartado_por=_usuario_de(sesion),
        motivo_del_descarte=motivo, anuladas=len(registros),
    )
    repo.auditar(
        ACCION_DESCARTAR, ENTIDAD_AUDITADA, importacion_id,
        {"archivo": resumen["archivo"], "anuladas": len(registros), "motivo": motivo},
    )
    resumenes.publicar(sesion, importacion_id, resumen)
    return resumenes.publico(resumen)


# SIMULADO: lo reemplaza el issue #15
def resumen_importacion(sesion: Sesion, importacion_id: UUID) -> dict[str, Any] | None:
    """Qué se leyó, qué se guardó y qué filas quedaron con problemas, o None si no existe.

    Solo la ve una persona de la entidad que importó, con cualquier rol de entidad (CA-16): para un
    comerciante, un entregador o otra organización es como si no existiera. No lleva datos personales:
    solo conteos, el mapeo y los motivos de cada fila que no se guardó, y ningún motivo repite una celda.
    """
    if not sesion.claims.es_de_entidad:
        return None
    resumen = resumenes.vigente(sesion, _organizacion_de(sesion), importacion_id)
    return None if resumen is None else resumenes.publico(resumen)


# SIMULADO: lo reemplaza el issue #15
def registros_de_importacion(sesion: Sesion, importacion_id: UUID) -> list[Fila]:
    """Registros de ayuda guardados por una importación, de la organización de la sesión.

    Un registro anulado (por un descarte) ya no sale. Sus ids nacen de la importación y del número de
    fila, así que se encuentran sin guardar nada más en la tabla.
    """
    resumen = resumenes.vigente(sesion, _organizacion_de(sesion), importacion_id)
    filas = MAX_FILAS if resumen is None else int(resumen.get("filas_leidas") or MAX_FILAS)
    ids = {guardado.id_de_registro(UUID(str(importacion_id)), n) for n in range(1, filas + 1)}
    return [f for f in sesion.repo("ingesta").listar("registro_ayuda") if f["id"] in ids]


# SIMULADO: lo reemplaza el issue #15
def listar_registros_de_ayuda(sesion: Sesion) -> list[Fila]:
    """Todos los registros de ayuda vigentes de la organización de la sesión.

    Traen el seudónimo del documento, para que conciliación y puntaje los crucen; quien
    los reciba no los devuelve a la API sin `esquema.proyectar`.
    """
    return sesion.repo("ingesta").listar("registro_ayuda")


# SIMULADO: lo reemplaza el issue #15
def vincular_registro(sesion: Sesion, registro_id: UUID | str, beneficiario_id: UUID | str) -> Fila:
    """Vincula un registro de ayuda sin vínculo con un beneficiario del padrón.

    Lo llama conciliación cuando una persona confirma una coincidencia (regla 1). Repetir
    el mismo vínculo no cambia nada; vincular a otro beneficiario es un conflicto.
    """
    repo = sesion.repo("ingesta")
    registro = repo.obtener("registro_ayuda", registro_id)
    if registro is None:
        raise NoEncontrado("El registro de ayuda no existe o la sesión no puede verlo.")
    if identidad.obtener_beneficiario(sesion, beneficiario_id) is None:
        raise NoEncontrado("El beneficiario no existe o la sesión no puede verlo.")
    if registro["anulado_en"] is not None:
        raise RegistroAnulado("El registro de ayuda está anulado.")
    if registro["beneficiario_id"] == str(beneficiario_id):
        return registro
    if registro["beneficiario_id"] is not None:
        raise Conflicto("El registro de ayuda ya está vinculado a otro beneficiario.")
    return repo.actualizar("registro_ayuda", registro_id, {"beneficiario_id": str(beneficiario_id)})


# SIMULADO: lo reemplaza el issue #15
def registros_de_ayuda_de(sesion: Sesion, beneficiario_id: UUID) -> list[Fila]:
    """Registros de ayuda vinculados a un beneficiario, con su fuente y su certeza."""
    return sesion.repo("ingesta").listar("registro_ayuda", filtros={"beneficiario_id": str(beneficiario_id)})
