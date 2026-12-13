"""Contrato público del módulo ingesta (issue 15).

Las funciones marcadas `# SIMULADO` leen CSV y XLSX de verdad, con el mapeo por nombre
de columna y la validación fila por fila de `_archivos.py`, y guardan en `registro_ayuda`
por el repositorio. El carril dueño las reemplaza sin cambiar la firma (ver
docs/desarrollo/contratos.md).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any
from uuid import UUID, uuid5

from ...nucleo import eventos, seudonimo, simulacion
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Prohibido, RegistroAnulado, Sesion, ValorInvalido
from ..identidad import contrato as identidad
from . import _archivos

ISSUE = 15

CERTEZA_MAXIMA_DE_FUENTE = 0.90  # ADR 0007: una entrega confirmada siempre pesa más que una histórica
_ESPACIO_IMPORTACION = UUID("0b1f9c1e-5a3a-4c52-9f0e-7c5f0a1d2e33")  # solo para derivar ids estables
_MAXIMO_DE_FILAS_PROBADAS = 50_001


def _id_de_importacion(organizacion_id: UUID, nombre_archivo: str, contenido: bytes) -> UUID:
    return uuid5(_ESPACIO_IMPORTACION, f"{organizacion_id}|{nombre_archivo}|{hashlib.sha256(contenido).hexdigest()}")


def _id_de_registro(importacion_id: UUID, fila: int) -> str:
    return str(uuid5(importacion_id, f"fila:{fila}"))


# SIMULADO: lo reemplaza el issue #15
def previsualizar_archivo(sesion: Sesion, *, nombre_archivo: str, contenido: bytes) -> dict[str, Any]:
    """Pasos 1 a 6 del flujo B sin guardar nada: formato, encabezados, mapeo propuesto y validación.

    Devuelve el formato y el delimitador, cada columna con el campo de TRAZA que se le
    propone (None si el sistema no tiene certeza), la forma de las primeras celdas
    (dígitos como 9, letras como a o A) y las filas con problemas con su motivo. No
    devuelve documentos, nombres ni teléfonos.
    """
    tabla = _archivos.leer_tabla(nombre_archivo, contenido)
    mapeo = _archivos.proponer_mapeo(tabla.encabezados)
    validacion = _archivos.validar(tabla, mapeo)
    return {
        "formato": tabla.formato,
        "delimitador": tabla.delimitador,
        "encabezados": tabla.encabezados,
        "mapeo": mapeo,
        "sin_mapear": [m["encabezado"] for m in mapeo if m["campo"] is None],
        "obligatorios_sin_columna": [c for c in _archivos.OBLIGATORIOS if c not in {m["campo"] for m in mapeo}],
        "forma_de_celdas": [[_archivos.forma_de_celda(c) for c in celdas] for _, celdas in tabla.filas[:3]],
        "filas_leidas": len(tabla.filas),
        "filas_en_blanco": tabla.en_blanco,
        "filas_validas": len(validacion.validas),
        "errores": validacion.errores,
    }


# SIMULADO: lo reemplaza el issue #15
def importar_archivo(
    sesion: Sesion, *, nombre_archivo: str, contenido: bytes, certeza_fuente: float
) -> UUID:
    """Importa un CSV o XLSX de una entidad y devuelve el id de la importación.

    La IA recibe solo encabezados y formas de celda, nunca documento, nombre ni
    teléfono. Publica `ImportacionGuardada` en la misma transacción.

    La simulación guarda solo las filas sin problemas (las demás quedan en
    `resumen_importacion` con su motivo) y no vincula nada: una coincidencia con el padrón
    la propone conciliación y la confirma una persona (regla 1). El id de la importación
    nace del contenido, así que repetirla no duplica registros. La certeza de la fuente
    se topa en 0,90.
    """
    c = sesion.claims
    organizacion = c.organizacion_id
    if not c.opera_su_organizacion or organizacion is None:
        raise Prohibido("Solo las entidades importan archivos.")
    if isinstance(certeza_fuente, bool) or not isinstance(certeza_fuente, (int, float)) or not 0 <= certeza_fuente <= 1:
        raise ValorInvalido("La certeza de la fuente es un número entre 0 y 1.")
    tabla = _archivos.leer_tabla(nombre_archivo, contenido)
    mapeo = _archivos.proponer_mapeo(tabla.encabezados)
    validacion = _archivos.validar(tabla, mapeo)
    importacion_id = _id_de_importacion(organizacion, nombre_archivo, contenido)
    certeza = min(float(certeza_fuente), CERTEZA_MAXIMA_DE_FUENTE)

    repo = sesion.repo("ingesta")
    guardadas = ya_existian = 0
    for fila in validacion.validas:
        ident = _id_de_registro(importacion_id, fila["fila"])
        if repo.obtener("registro_ayuda", ident) is not None:
            ya_existian += 1
            continue
        valores: dict[str, Any] = {
            "id": ident,
            "ciudad": fila["ciudad"],
            "direccion": fila["direccion"],
            "tipo_apoyo": fila["tipo_apoyo"],
            "descripcion": fila["descripcion"],
            "monto_cop": fila["monto_cop"],
            "fecha": fila["fecha"],
            "estado_entrega": fila["estado_entrega"],
            "archivo_origen": nombre_archivo,
            "certeza": certeza,
        }
        if fila["numero_documento"]:
            sello, version = seudonimo.seudonimo_documento(fila["tipo_documento"], fila["numero_documento"])
            valores.update(seudonimo_documento=sello, version_llave=version)
        personales = {k: fila[k] for k in ("nombre", "telefono", "negocio") if fila[k]}
        if personales:
            valores["contacto_cifrado"] = seudonimo.cifrar_campo(
                json.dumps(personales, ensure_ascii=False, sort_keys=True),
                tabla="registro_ayuda", campo="contacto_cifrado", id_fila=ident,
            )
        repo.insertar("registro_ayuda", valores)
        guardadas += 1

    resumen = {
        "importacion_id": str(importacion_id),
        "archivo": nombre_archivo,
        "formato": tabla.formato,
        "mapeo": mapeo,
        "certeza_de_la_fuente": certeza,
        "filas_leidas": len(tabla.filas),
        "filas_en_blanco": tabla.en_blanco,
        "guardadas": guardadas,
        "ya_existian": ya_existian,
        "con_problemas": len(validacion.errores),
        "errores": validacion.errores,
    }
    with simulacion.lock:
        simulacion.importaciones[str(importacion_id)] = {"organizacion_id": str(organizacion), **resumen}
    repo.auditar(
        "importacion.guardar", "registro_ayuda", importacion_id,
        {"archivo": nombre_archivo, "leidas": len(tabla.filas), "guardadas": guardadas, "con_problemas": len(validacion.errores)},
    )
    eventos.publicar(eventos.ImportacionGuardada(importacion_id=importacion_id, organizacion_id=organizacion), sesion)
    return importacion_id


# SIMULADO: lo reemplaza el issue #15
def resumen_importacion(sesion: Sesion, importacion_id: UUID) -> dict[str, Any] | None:
    """Qué se leyó, qué se guardó y qué filas quedaron con problemas, o None si no existe.

    Solo la ve la organización que importó. No lleva datos personales.
    """
    with simulacion.lock:
        resumen = simulacion.importaciones.get(str(importacion_id))
    if resumen is None or resumen["organizacion_id"] != str(sesion.claims.organizacion_id):
        return None
    return {k: v for k, v in resumen.items() if k != "organizacion_id"}


# SIMULADO: lo reemplaza el issue #15
def registros_de_importacion(sesion: Sesion, importacion_id: UUID) -> list[Fila]:
    """Registros de ayuda guardados por una importación, de la organización de la sesión."""
    ids = {_id_de_registro(importacion_id, n) for n in range(1, _MAXIMO_DE_FILAS_PROBADAS)}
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
