"""Contrato público del módulo conciliación (issue 16).

Las funciones usan el motor de `motor.py` (reglas exactas, comparación difusa, señales de apoyo,
puntaje con motivos y bandas, ADR 0006) sobre los registros de ayuda y el padrón de la organización.
Corre en el servidor, sin modelo de lenguaje y sin red. Ninguna banda vincula: una persona confirma
o rechaza cada coincidencia y queda en la auditoría (regla 1).

PENDIENTE-REVISION (lo que este contrato no puede cerrar solo, sin tocar el núcleo ni otro carril):
- Las coincidencias no tienen tabla. Se calculan al consultar y su estado (resoluciones y umbrales
  por organización) vive en memoria, en `estado.py`; por eso las funciones conservan la marca
  `# SIMULADO` que exige `test_fronteras.py`. Ese estado no viaja con la transacción de la sesión:
  si la sesión se revierte después de que la función devolvió, el rechazo o el umbral quedan vigentes
  sin su auditoría, y cada proceso del servidor tiene el suyo. Con las tablas (`coincidencia` y
  `umbral_conciliacion`, del carril 1) se guardan los pares con su puntaje y sus motivos, el cambio
  de umbral y su auditoría viajan en la misma transacción, y se quita la marca.
- Cada consulta recalcula los pares; no hay coincidencias guardadas. `coincidencias_de` ya solo
  recorre el padrón para los registros con una coincidencia muy alta, pero el costo sigue creciendo
  con el tamaño del padrón: con la tabla `coincidencia`, calculada al importar (CL-8, proceso
  trabajador), la lectura deja de recalcular.
- No existe el evento de coincidencia propuesta (bandas muy alta y media): `nucleo.eventos` solo trae
  `CoincidenciaResuelta`, que sí se publica al confirmar o rechazar.
- Los archivos importados no traen ubicación ni identificador en la fuente, así que esas dos señales
  solo entran cuando el registro las trae; el motor ya las puntúa (ver `test_conciliacion_motor.py`).
- La distancia es la de Haversine del motor; con PostgreSQL será `ST_Distance` (ADR 0006).
- La huella de un par rechazado es un hash SHA-256 en memoria; al persistirla debe ser un HMAC con la
  llave del índice ciego.
- El documento exacto pesa 1 (el motor fusionado en el PR 53 lo traía en 0,90) para que una coincidencia
  exacta pendiente siga valiendo certeza 1 en el puntaje (ADR 0007) y no cambie la prioridad de entregas.
  Valor sin calibrar, con su versión de parámetros.
- Los tipos de apoyo se comparan con el catálogo de `nucleo/catalogos.py`; el que no empareja se compara
  normalizado, tal como llegó.
- Pruebas solo con el backend JSON: con PostgreSQL el cruce entre entidades devuelve vacío (ver `nucleo/cruce.py`).
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid5

from ...nucleo import catalogos, configuracion, cruce, eventos, seudonimo, simulacion
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Prohibido, Sesion, ValorInvalido
from ..identidad import contrato as identidad
from ..ingesta import contrato as ingesta
from ..observatorio import contrato as observatorio
from ..registro import contrato as registro
from . import estado
from .motor import (
    BANDA_BAJA,
    BANDA_MUY_ALTA,
    CAMPO_DIRECCION,
    CAMPO_DOCUMENTO,
    CAMPO_IDENTIFICADOR,
    CAMPO_NEGOCIO,
    CAMPO_REPRESENTANTE,
    CAMPO_TELEFONO,
    CAMPO_TELEFONO_Y_LOCAL,
    CAMPO_UBICACION,
    CLASE_POSIBLE_COMPLEMENTO,
    CLASE_POSIBLE_DUPLICADO,
    Coincidencia,
    Pesos,
    RegistroComparable,
    Umbrales,
    asignar_acciones,
    clase_de_cruce,
    comparar,
    son_candidatos,
)
from .similitud import normalizar_direccion, normalizar_texto

ISSUE = 16

# --- CONSTANTS ------------------------------------------------------------

_REGISTRO = logging.getLogger(__name__)
_AVISADOS: set[str] = set()  # unreadable contacts already logged, so a loop over the padrón does not repeat the warning
_MAXIMO_DE_AVISADOS = 10_000
_ESPACIO = UUID("6c2a7d54-1b80-4d0c-8a5e-3f9d0b7a4c21")
PESOS_DE_ENTREGA = {"confirmada": 1.0, "reportada": 1.0}  # el cruce solo pregunta si hay, no cuánto pesa
PESOS = Pesos()  # system weights: fixed by the team, never by an organization
ESTADO_PENDIENTE = "pendiente"
ESTADO_CONFIRMADA = "confirmada"
ESTADO_RECHAZADA = "rechazada"
RESOLUCIONES = (ESTADO_CONFIRMADA, ESTADO_RECHAZADA)
TIPO_EXACTA = "exacta"
TIPO_DIFUSA = "difusa"
TIPO_APOYO = "apoyo"
TIPO_COMBINADA = "combinada"
TIPO_DE_CAMPO = {
    CAMPO_DOCUMENTO: TIPO_EXACTA,
    CAMPO_TELEFONO: TIPO_EXACTA,
    CAMPO_NEGOCIO: TIPO_DIFUSA,
    CAMPO_REPRESENTANTE: TIPO_DIFUSA,
    CAMPO_DIRECCION: TIPO_DIFUSA,
    CAMPO_UBICACION: TIPO_APOYO,
    CAMPO_IDENTIFICADOR: TIPO_APOYO,
    CAMPO_TELEFONO_Y_LOCAL: TIPO_COMBINADA,
}
CAMPOS_CON_VALOR_VISIBLE = (CAMPO_NEGOCIO, CAMPO_REPRESENTANTE, CAMPO_DIRECCION)  # the other fields show only similarity
MENSAJE_UMBRAL_INVALIDO = "Cada umbral es un número entre 0 y 1."
MENSAJE_BANDA_BAJA = "Una coincidencia de banda baja no está en la cola de revisión: los registros siguen separados."


# --- MODELS ---------------------------------------------------------------

# One scored pair of a registro de ayuda and a padrón member, with what the engine compared.
@dataclass(frozen=True)
class _Par:
    registro: Fila
    miembro: Fila
    comparable_registro: RegistroComparable
    comparable_miembro: RegistroComparable
    coincidencia: Coincidencia
    huella: str

    @property
    def id(self) -> str:
        return str(uuid5(_ESPACIO, f"{self.registro['id']}|{self.miembro['id']}"))


# The padrón a session sees (own members and the citizen records its entity took), read once per computation:
# thresholds, zone cities, the member list and each member's views are loaded the first time they are needed.
class _Padron:
    def __init__(self, sesion: Sesion) -> None:
        self.sesion = sesion
        self.organizacion_id = str(sesion.claims.organizacion_id)
        self.umbrales = estado.umbrales_de(self.organizacion_id)
        self._ciudades: dict[str, str] | None = None
        self._miembros: list[Fila] | None = None
        self._variantes: dict[str, list[RegistroComparable]] = {}

    @property
    def miembros(self) -> list[Fila]:
        if self._miembros is None:
            self._miembros = identidad.listar_beneficiarios(self.sesion)
        return self._miembros

    # Views of a member (one per business, or one without), computed once.
    def variantes_de(self, miembro: Fila) -> list[RegistroComparable]:
        if miembro["id"] not in self._variantes:
            if self._ciudades is None:
                self._ciudades = _ciudades_de_zonas(self.sesion)
            self._variantes[miembro["id"]] = _variantes_de_miembro(self.sesion, miembro, self._ciudades, self.organizacion_id)
        return self._variantes[miembro["id"]]

    # Best-scoring view of a member against one record, or None when the pair is not a candidate (same city or same document).
    def mejor_par(self, registro_: Fila, comparable: RegistroComparable, miembro: Fila) -> _Par | None:
        mejor: _Par | None = None
        for variante in self.variantes_de(miembro):
            if not son_candidatos(comparable, variante):
                continue
            c = comparar(comparable, variante, pesos=PESOS, umbrales=self.umbrales)
            if mejor is None or c.puntaje > mejor.coincidencia.puntaje:
                mejor = _Par(registro_, miembro, comparable, variante, c, _huella(comparable, variante))
        return mejor


# --- HELPERS --------------------------------------------------------------

# Raw bytes of a binary column, whether the store returns base64 text or bytes.
def _bytes(valor: Any) -> bytes:
    return base64.b64decode(valor) if isinstance(valor, str) else bytes(valor)


# Document pseudonym with its key version, so two key versions never compare equal by accident.
def _sello(fila: Fila) -> bytes | None:
    if fila.get("seudonimo_documento") is None:
        return None
    return int(fila.get("version_llave") or 0).to_bytes(2, "big") + _bytes(fila["seudonimo_documento"])


# Logs an unreadable contact once per row, with table and id only; never what it said.
def _avisar_contacto_ilegible(tabla: str, id_fila: str) -> None:
    clave = f"{tabla}|{id_fila}"
    if clave in _AVISADOS:
        return
    if len(_AVISADOS) >= _MAXIMO_DE_AVISADOS:
        _AVISADOS.clear()
    _AVISADOS.add(clave)
    _REGISTRO.warning("conciliacion: contacto ilegible en %s %s; se compara como ausente", tabla, id_fila)


# Decrypts the contact of a row in memory; an unreadable contact is logged and compared as missing (CL-1).
def _leer_contacto(fila: Fila, tabla: str) -> dict[str, str]:
    if not fila.get("contacto_cifrado"):
        return {}
    try:
        crudo = seudonimo.descifrar_campo(
            _bytes(fila["contacto_cifrado"]), tabla=tabla, campo="contacto_cifrado", id_fila=fila["id"]
        )
        contenido = json.loads(crudo)
    except (seudonimo.CifradoInvalido, configuracion.ConfigInvalida, ValueError):
        _avisar_contacto_ilegible(tabla, fila["id"])
        return {}
    if not isinstance(contenido, dict):
        return {}
    return {str(k): str(v) for k, v in contenido.items() if isinstance(v, (str, int)) and str(v).strip()}


# Blind index of the phone, never the number; None when the phone is missing or not valid.
def _indice_telefono(contacto: dict[str, str]) -> bytes | None:
    if not contacto.get("telefono"):
        return None
    try:
        return seudonimo.indice_ciego("telefono", contacto["telefono"])[0]
    except seudonimo.ContactoInvalido:
        return None


# (latitude, longitude) of a GeoJSON point; None when there is no valid point.
def _punto(geojson: Any) -> tuple[float, float] | None:
    if not isinstance(geojson, dict) or geojson.get("type") != "Point":
        return None
    coordenadas = geojson.get("coordinates")
    if not isinstance(coordenadas, (list, tuple)) or len(coordenadas) < 2:
        return None
    longitud, latitud = coordenadas[0], coordenadas[1]
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (longitud, latitud)):
        return None
    return (float(latitud), float(longitud))


# What the engine compares for a registro de ayuda from a file; the contact is decrypted only here, in memory.
def _comparable_de_registro(fila: Fila) -> RegistroComparable:
    contacto = _leer_contacto(fila, "registro_ayuda")
    return RegistroComparable(
        id=fila["id"],
        organizacion_id=fila["organizacion_id"],
        ciudad=fila["ciudad"] or "",
        seudonimo_documento=_sello(fila),
        indice_telefono=_indice_telefono(contacto),
        nombre_negocio=contacto.get("negocio"),
        representante=contacto.get("nombre"),
        direccion=fila.get("direccion"),
        tipo_apoyo=fila.get("tipo_apoyo"),
        anulado=fila.get("anulado_en") is not None,
    )


# What the engine compares for a padrón member: one view per business (a person can have several), or one without.
# The member belongs to the padrón of the session's organization, also when it is a citizen record the entity took.
def _variantes_de_miembro(
    sesion: Sesion, miembro: Fila, ciudades: dict[str, str], organizacion_id: str
) -> list[RegistroComparable]:
    contacto = _leer_contacto(miembro, "beneficiario")
    base: dict[str, Any] = {
        "id": miembro["id"],
        "organizacion_id": organizacion_id,
        "seudonimo_documento": _sello(miembro),
        "indice_telefono": _indice_telefono(contacto),
        "representante": contacto.get("nombre"),
        "direccion": contacto.get("direccion"),
        "anulado": miembro.get("anulado_en") is not None,
    }
    negocios = registro.listar_negocios(sesion, UUID(miembro["id"]))
    if not negocios:
        return [RegistroComparable(ciudad="", **base)]
    return [
        RegistroComparable(
            ciudad=ciudades.get(negocio["zona_codigo"] or "", ""),
            nombre_negocio=negocio["nombre"],
            ubicacion=_punto(negocio["ubicacion"]),
            **base,
        )
        for negocio in negocios
    ]


# Fingerprint of the compared values of both sides, ids excluded: a rejected pair stays rejected until one changes (CL-10).
def _huella(registro_: RegistroComparable, miembro: RegistroComparable) -> str:
    def valores(c: RegistroComparable) -> list[Any]:
        return [
            None if c.seudonimo_documento is None else c.seudonimo_documento.hex(),
            None if c.indice_telefono is None else c.indice_telefono.hex(),
            normalizar_texto(c.nombre_negocio),
            normalizar_texto(c.representante),
            normalizar_direccion(c.direccion),
            None if c.ubicacion is None else [round(c.ubicacion[0], 6), round(c.ubicacion[1], 6)],
            normalizar_texto(c.identificador_fuente),
        ]

    cuerpo = json.dumps([valores(registro_), valores(miembro), miembro.id], sort_keys=True)
    return hashlib.sha256(cuerpo.encode("utf-8")).hexdigest()


# True when the pair deserves to be listed: a band above low, exact evidence, or a pair the support signals held back.
def _es_coincidencia(c: Coincidencia) -> bool:
    exacta = any(m.campo in (CAMPO_DOCUMENTO, CAMPO_TELEFONO) and m.aporte > 0 for m in c.motivos)
    return c.banda != BANDA_BAJA or c.limitada_a_baja or exacta


# Zone code -> city, so a padrón member without a city of its own takes the one of its business.
def _ciudades_de_zonas(sesion: Sesion) -> dict[str, str]:
    return {z["codigo"]: z["ciudad"] for z in observatorio.listar_zonas(sesion)}


# A record with only what its row shows (city and document pseudonym), to rule candidates in or out before decrypting its contact.
def _comparable_ligero(fila: Fila) -> RegistroComparable:
    return RegistroComparable(
        id=fila["id"],
        organizacion_id=fila["organizacion_id"],
        ciudad=fila["ciudad"] or "",
        seudonimo_documento=_sello(fila),
        anulado=fila.get("anulado_en") is not None,
    )


# Scores every candidate pair of the given registros against the padrón and assigns the review action (CL-5).
def _calcular(sesion: Sesion, registros: list[Fila]) -> list[_Par]:
    padron = _Padron(sesion)
    pares: list[_Par] = []
    for r in registros:
        comparable = _comparable_de_registro(r)
        for b in padron.miembros:
            # 1. A record already linked to someone is paired only with that person; the rest pair with the whole padrón.
            if r["beneficiario_id"] not in (None, b["id"]):
                continue
            par = padron.mejor_par(r, comparable, b)
            if par is not None and _es_coincidencia(par.coincidencia):
                pares.append(par)
    # 2. Two very high matches of the same record go to human review, none as a direct proposal.
    acciones = asignar_acciones(p.coincidencia for p in pares)
    return [replace(p, coincidencia=c) for p, c in zip(pares, acciones)]


# Scores one padrón member against the registros that could pair with it, without walking the padrón unless it matters.
def _calcular_de_miembro(sesion: Sesion, miembro_id: str) -> list[_Par]:
    padron = _Padron(sesion)
    objetivo = identidad.obtener_beneficiario(sesion, UUID(miembro_id))
    if objetivo is None:
        return []
    # 1. Records that could pair with the member, ruled in or out with the row alone, before any contact is decrypted.
    variantes = padron.variantes_de(objetivo)
    candidatos = [
        r for r in ingesta.listar_registros_de_ayuda(sesion)
        if r["beneficiario_id"] in (None, miembro_id)
        and any(son_candidatos(_comparable_ligero(r), v) for v in variantes)
    ]
    # 2. The member against each candidate record.
    propios: list[_Par] = []
    for r in candidatos:
        par = padron.mejor_par(r, _comparable_de_registro(r), objetivo)
        if par is not None and _es_coincidencia(par.coincidencia):
            propios.append(par)
    # 3. The action of a very high match depends on the other members' very high matches with the same free record (CL-5);
    #    a record already linked to this member pairs with nobody else, and a medium match never depends on the rest.
    rivales: list[_Par] = []
    for par in propios:
        if par.coincidencia.banda != BANDA_MUY_ALTA or par.registro["beneficiario_id"] is not None:
            continue
        for otro in padron.miembros:
            if otro["id"] == miembro_id:
                continue
            rival = padron.mejor_par(par.registro, par.comparable_registro, otro)
            if rival is not None and rival.coincidencia.banda == BANDA_MUY_ALTA:
                rivales.append(rival)
    acciones = asignar_acciones(p.coincidencia for p in [*propios, *rivales])
    return [replace(p, coincidencia=c) for p, c in zip(propios, acciones)]


# Reasons of a match as the review screen shows them: similarity and contribution per field, meters for the location,
# and the written reason ("mismo teléfono y mismo local") for the evidence that combines two fields.
def _motivos_de(par: _Par, *, con_valores: bool) -> list[dict[str, Any]]:
    filas: list[dict[str, Any]] = []
    for m in sorted(par.coincidencia.motivos, key=lambda x: (-x.aporte, x.campo)):
        fila: dict[str, Any] = {
            "campo": m.campo,
            "tipo": TIPO_DE_CAMPO[m.campo],
            "peso": getattr(PESOS, m.campo),
            "similitud": m.similitud,
            "aporte": round(m.aporte, 4),
        }
        if m.distancia_m is not None:
            fila["distancia_m"] = m.distancia_m
        if m.texto is not None:
            fila["texto"] = m.texto
        if con_valores and m.campo in CAMPOS_CON_VALOR_VISIBLE:
            fila["valor_registro"] = getattr(par.comparable_registro, m.campo)
            fila["valor_padron"] = getattr(par.comparable_miembro, m.campo)
        filas.append(fila)
    return filas


# The row of a match with its state; `rechazos` are the rejections of the organization by fingerprint.
def _fila_de(par: _Par, umbrales: Umbrales, rechazos: dict[str, dict[str, Any]], *, con_valores: bool = False) -> Fila:
    c, r = par.coincidencia, par.registro
    resolucion: dict[str, Any] | None
    if r["beneficiario_id"] == par.miembro["id"]:
        nombre_estado = ESTADO_CONFIRMADA
        resolucion = estado.confirmacion_de(par.id)
    elif par.huella in rechazos:
        nombre_estado, resolucion = ESTADO_RECHAZADA, rechazos[par.huella]
    else:
        nombre_estado, resolucion = ESTADO_PENDIENTE, None
    return {
        "id": par.id,
        "registro_ayuda_id": r["id"],
        "beneficiario_id": par.miembro["id"],
        "organizacion_id": r["organizacion_id"],
        "puntaje": c.puntaje,
        "banda": c.banda,
        "accion": c.accion if nombre_estado == ESTADO_PENDIENTE else None,
        "limitada_a_baja": c.limitada_a_baja,
        "motivos": _motivos_de(par, con_valores=con_valores),
        "umbrales": {"muy_alta": umbrales.muy_alta, "media": umbrales.media},
        "version_de_parametros": c.version_de_parametros,
        "estado": nombre_estado,
        "resuelta_por": None if resolucion is None else resolucion["por"],
        "resuelta_en": None if resolucion is None else resolucion["en"],
        "tipo_apoyo": r["tipo_apoyo"],
        "fecha": r["fecha"],
        "archivo_origen": r["archivo_origen"],
        "certeza_fuente": r["certeza"],
    }


# Rows of the matches, best score first, with the thresholds of the organization.
def _filas_de(sesion: Sesion, pares: list[_Par], *, con_valores: bool = False) -> list[Fila]:
    org = str(sesion.claims.organizacion_id)
    umbrales, rechazos = estado.umbrales_de(org), estado.rechazos_de(org)
    filas = [_fila_de(p, umbrales, rechazos, con_valores=con_valores) for p in pares]
    return sorted(filas, key=lambda f: (-f["puntaje"], f["id"]))


# A match by its id among everything the session can see, with its pair; None when it does not exist for the session.
def _buscar(sesion: Sesion, coincidencia_id: UUID, *, con_valores: bool = False) -> tuple[_Par, Fila] | None:
    pares = _calcular(sesion, ingesta.listar_registros_de_ayuda(sesion))
    par = next((p for p in pares if p.id == str(coincidencia_id)), None)
    if par is None:
        return None
    return par, _filas_de(sesion, [par], con_valores=con_valores)[0]


# The support type as the shared catalog names it; what the catalog does not know is compared normalized, as it came.
def _tipo_de_apoyo(texto: str | None) -> str:
    return catalogos.normalizar_tipo_apoyo(texto) or normalizar_texto(texto)


# Current UTC time as text, for the resolution record.
def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


# Validates one threshold sent by the caller: a real number, not a boolean.
def _umbral_valido(valor: Any) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise ValorInvalido(MENSAJE_UMBRAL_INVALIDO)
    return float(valor)


# The thresholds of an organization as the review screen shows them.
def _fila_de_umbrales(org: str) -> Fila:
    u = estado.umbrales_de(org)
    return {"muy_alta": u.muy_alta, "media": u.media, "version_de_parametros": PESOS.version}


# --- MAIN -----------------------------------------------------------------

# SIMULADO: lo reemplaza el issue #16
def buscar_coincidencias(sesion: Sesion, importacion_id: UUID) -> list[Fila]:
    """Compara una importación con el padrón de la entidad y devuelve coincidencias con su banda.

    Trae las de cualquier estado (pendiente, confirmada o rechazada), la de mayor puntaje primero, cada
    una con su puntaje de 0 a 1, su banda según los umbrales vigentes de la organización, sus motivos
    (similitud y aporte por campo; la ubicación solo como distancia en metros) y su acción: la muy alta
    llega como propuesta de vinculación, la media y la muy alta ambigua como revisión humana. Ninguna
    vincula por sí sola: la vinculación la confirma una persona con `resolver_coincidencia` (regla 1).
    Solo las entidades; el entregador, el comerciante y la ciudadanía no consultan coincidencias.
    """
    simulacion.exigir_entidad(sesion, "Las coincidencias")
    registros = ingesta.registros_de_importacion(sesion, importacion_id)
    if not registros and ingesta.resumen_importacion(sesion, importacion_id) is None:
        raise NoEncontrado("La importación no existe o la sesión no puede verla.")
    return _filas_de(sesion, _calcular(sesion, registros))


# SIMULADO: lo reemplaza el issue #16
def coincidencias_de(sesion: Sesion, beneficiario_id: UUID) -> list[Fila]:
    """Coincidencias de un beneficiario del padrón con los registros de ayuda de la organización.

    Lo usa puntaje: una pendiente de banda muy alta o media cuenta en parte, una confirmada
    cuenta completa y una rechazada deja de contar; la de banda baja no cuenta. Misma forma que
    `buscar_coincidencias`. Solo las entidades.
    """
    simulacion.exigir_entidad(sesion, "Las coincidencias")
    return _filas_de(sesion, _calcular_de_miembro(sesion, str(beneficiario_id)))


# SIMULADO: lo reemplaza el issue #16
def detalle_de_coincidencia(sesion: Sesion, coincidencia_id: UUID) -> Fila:
    """Una coincidencia con todo lo que la pantalla de revisión muestra de ella (CA-8).

    Trae los umbrales vigentes, el puntaje, la banda y, por cada campo comparado, su similitud y su
    aporte. Los textos (nombre del negocio, representante y dirección) llevan el valor de los dos
    registros, que son de la propia entidad; el documento y el teléfono solo muestran si coinciden, y
    la ubicación solo la distancia en metros, nunca las coordenadas. Solo las entidades.
    """
    simulacion.exigir_entidad(sesion, "Las coincidencias")
    encontrada = _buscar(sesion, coincidencia_id, con_valores=True)
    if encontrada is None:
        raise NoEncontrado("La coincidencia no existe o la sesión no puede verla.")
    return encontrada[1]


# SIMULADO: lo reemplaza el issue #16
def resolver_coincidencia(
    sesion: Sesion, coincidencia_id: UUID, resolucion: Literal["confirmada", "rechazada"]
) -> Fila:
    """Una persona confirma o rechaza. Publica `CoincidenciaResuelta`. Regla 1.

    Confirmar vincula el registro de ayuda con el beneficiario; rechazar hace que deje de contar y que
    la misma pareja con los mismos valores no se vuelva a proponer. Una de banda baja no se resuelve:
    sus registros siguen separados. Ambas dejan en la auditoría quién y cuándo. Repetir la misma
    resolución no cambia nada y conserva la primera con su autor; resolver al revés es un conflicto
    (CL-9). Sin permiso, o sin una persona identificada, es `Prohibido` y no cambia nada (CL-7).
    """
    c = sesion.claims
    if not c.opera_su_organizacion or c.usuario_id is None:
        raise Prohibido("Una persona de la entidad, identificada, es quien confirma o rechaza (regla 1).")
    if resolucion not in RESOLUCIONES:
        raise ValorInvalido("La resolución es 'confirmada' o 'rechazada'.")
    encontrada = _buscar(sesion, coincidencia_id)
    if encontrada is None:
        raise NoEncontrado("La coincidencia no existe o la sesión no puede verla.")
    par, actual = encontrada
    if actual["estado"] == resolucion:
        return actual
    if actual["estado"] != ESTADO_PENDIENTE:
        raise Conflicto(f"La coincidencia ya fue {actual['estado']}.")
    if actual["banda"] == BANDA_BAJA:
        raise Conflicto(MENSAJE_BANDA_BAJA)
    # 1. A confirmation links the record to the person; the link is the only way a match becomes one.
    if resolucion == ESTADO_CONFIRMADA:
        ingesta.vincular_registro(sesion, par.registro["id"], par.miembro["id"])
    # 2. The resolution is remembered first, so subscribers that read the matches already see it.
    ahora = _ahora()
    previo = estado.guardar_resolucion(par.id, {
        "resolucion": resolucion, "por": str(c.usuario_id), "en": ahora, "huella": par.huella,
        "organizacion_id": str(c.organizacion_id),
    })
    try:
        # 3. The audit keeps who and when; the event lets puntaje count the match as confirmed or stop counting it.
        sesion.repo("conciliacion").auditar("coincidencia.resolver", "coincidencia", par.id, {"resolucion": resolucion})
        eventos.publicar(
            eventos.CoincidenciaResuelta(
                coincidencia_id=UUID(par.id), organizacion_id=UUID(actual["organizacion_id"]), resolucion=resolucion
            ),
            sesion,
        )
    except BaseException:
        estado.restaurar_resolucion(par.id, par.huella, previo)
        raise
    return {**actual, "estado": resolucion, "accion": None, "resuelta_por": str(c.usuario_id), "resuelta_en": ahora}


# SIMULADO: lo reemplaza el issue #16
def umbrales_vigentes(sesion: Sesion) -> Fila:
    """Los umbrales de banda de la organización: `muy_alta` y `media`, sobre el puntaje de 0 a 1.

    Sin cambios son los iniciales del ADR 0006 (0,85 y 0,60, sin calibrar). Es lo que la pantalla de
    revisión muestra junto a cada coincidencia. Solo las entidades.
    """
    simulacion.exigir_entidad(sesion, "Los umbrales de conciliación")
    return _fila_de_umbrales(str(sesion.claims.organizacion_id))


# SIMULADO: lo reemplaza el issue #16
def cambiar_umbrales(sesion: Sesion, *, muy_alta: float, media: float) -> Fila:
    """Cambia los umbrales de banda de la organización y deja el cambio en la auditoría (CA-7).

    Deben cumplir 0 < media < muy_alta <= 1. Solo quienes operan una entidad, identificados. Las
    coincidencias se recalculan con el valor nuevo la próxima vez que se consultan. Un cambio que
    no cambia nada no deja registro.
    """
    simulacion.exigir_operador(sesion, "Cambiar los umbrales de conciliación")
    c = sesion.claims
    if c.usuario_id is None:
        raise Prohibido("Los umbrales los cambia una persona identificada.")
    org = str(c.organizacion_id)
    try:
        nuevos = Umbrales(muy_alta=_umbral_valido(muy_alta), media=_umbral_valido(media))
    except ValueError as exc:
        raise ValorInvalido(str(exc)) from exc
    antes = estado.umbrales_de(org)
    if nuevos == antes:
        return _fila_de_umbrales(org)
    previo = estado.fijar_umbrales(org, nuevos, por=str(c.usuario_id), en=_ahora())
    try:
        sesion.repo("conciliacion").auditar("umbral.cambiar", "umbral", org, {
            "antes": {"muy_alta": antes.muy_alta, "media": antes.media},
            "despues": {"muy_alta": nuevos.muy_alta, "media": nuevos.media},
        })
    except BaseException:
        estado.restaurar_umbrales(org, previo)
        raise
    return _fila_de_umbrales(org)


# SIMULADO: lo reemplaza el issue #16
def clasificar_cruce(
    sesion: Sesion, tipo_documento: str, numero_documento: str, tipo_apoyo: str
) -> Literal["posible duplicado", "posible complemento"] | None:
    """Devuelve solo la clase del cruce con otras entidades, nunca quién ni qué recibió.

    Parte siempre del padrón de la propia entidad: si la persona no está en él, devuelve
    None sin mirar nada más (CA-13). Con el mismo tipo de apoyo en otra entidad es "posible
    duplicado"; con otro tipo, "posible complemento"; sin nada, None (CA-12). Los tipos de apoyo
    de las otras entidades llegan del núcleo (`nucleo.cruce`), que no entrega filas: aquí
    solo se decide la clase, con la regla del motor.
    """
    if not sesion.claims.es_de_entidad:
        raise Prohibido("El cruce entre entidades lo consultan las entidades autorizadas.")
    propia = identidad.buscar_beneficiario_por_documento(sesion, tipo_documento, numero_documento)
    if propia is None:
        return None
    personas = seudonimo.seudonimos_candidatos(tipo_documento, numero_documento)
    tipos_ajenos = cruce.tipos_de_apoyo_en_otras_entidades(sesion, personas, PESOS_DE_ENTREGA)
    if not tipos_ajenos:
        return None
    propio = _tipo_de_apoyo(tipo_apoyo)
    duplicado = any(clase_de_cruce(propio, _tipo_de_apoyo(tipo)) == CLASE_POSIBLE_DUPLICADO for tipo in tipos_ajenos)
    return "posible duplicado" if duplicado else "posible complemento"


# SIMULADO: lo reemplaza el issue #16
def senales_de_registro_ciudadano(sesion: Sesion) -> list[Fila]:
    """Registros ciudadanos que podrían ser los de personas que la entidad ya conoce.

    Lo que un comerciante registra por su cuenta no lo ve ninguna entidad. Aquí aparece solo como
    señal: `{"registro_ciudadano_id", "clase", "senal"}`, sin nombre, teléfono, documento ni
    negocio. La clase es "posible duplicado" si la persona ya está en el padrón de la entidad y
    "posible complemento" si la entidad solo la conoce por un registro de ayuda de sus archivos.
    La señal es el documento exacto (ADR 0006) o el teléfono, por su índice ciego (#128, CA-3):
    `senal` vale "documento", "telefono" o "telefono y local" cuando además coincide el nombre
    del negocio. El nombre del local solo refuerza; por sí solo no da señal. El teléfono de los
    archivos propios se descifra en memoria, como en el resto de la conciliación, y no sale de aquí.

    PENDIENTE-REVISION: en PostgreSQL el cruce pasa por la simulación de `nucleo.cruce`; la función
    SQL con permisos propios que devuelva solo el identificador y la clase sigue pendiente.

    Parte siempre de lo que la entidad ya tiene: si no conoce a la persona, no hay señal, así que
    nadie recorre el registro ciudadano adivinando documentos. Con el identificador la entidad
    puede tomar el registro (`identidad.tomar_registro`) y verlo completo; los que ya tomó no
    aparecen. Solo las entidades autorizadas.
    """
    simulacion.exigir_entidad(sesion, "La señal de registros ciudadanos")
    propia = None if sesion.claims.organizacion_id is None else str(sesion.claims.organizacion_id)
    padron = {
        (b["seudonimo_documento"], b["version_llave"])
        for b in identidad.listar_beneficiarios(sesion) if b["organizacion_id"] == propia
    }
    en_archivos = {
        (r["seudonimo_documento"], r["version_llave"])
        for r in ingesta.listar_registros_de_ayuda(sesion) if r["seudonimo_documento"] is not None
    }
    tomados = {t["beneficiario_id"] for t in identidad.listar_tomas(sesion)}
    coincidentes = cruce.registros_ciudadanos_que_coinciden(sesion, padron | en_archivos)
    por_registro: dict[str, Fila] = {}
    for persona, registro_id in coincidentes.items():
        clase = CLASE_POSIBLE_DUPLICADO if persona in padron else CLASE_POSIBLE_COMPLEMENTO
        por_registro[registro_id] = {"registro_ciudadano_id": registro_id, "clase": clase, "senal": "documento"}
    clases, locales = _telefonos_propios(sesion, propia)
    for clave, registro_id, senal in cruce.registros_ciudadanos_por_telefono(sesion, locales):
        previa = por_registro.get(registro_id)
        if previa is None:
            por_registro[registro_id] = {"registro_ciudadano_id": registro_id, "clase": clases[clave], "senal": senal}
        elif clases[clave] == CLASE_POSIBLE_DUPLICADO:
            previa["clase"] = CLASE_POSIBLE_DUPLICADO  # gana la clase más fuerte; la señal sigue siendo el documento
    senales = [f for registro_id, f in por_registro.items() if registro_id not in tomados]
    return sorted(senales, key=lambda f: f["registro_ciudadano_id"])


# Phone blind indexes the entity already holds: the class each would produce and the shop names next to it (#128, CA-3).
def _telefonos_propios(
    sesion: Sesion, propia: str | None
) -> tuple[dict[tuple[str, int], str], dict[tuple[str, int], set[str]]]:
    clases: dict[tuple[str, int], str] = {}
    locales: dict[tuple[str, int], set[str]] = {}
    for b in identidad.listar_beneficiarios(sesion):
        if b["organizacion_id"] == propia and b.get("telefono_indice_ciego") is not None:
            clave = (_b64_texto(b["telefono_indice_ciego"]), b["telefono_version_indice"])
            clases[clave] = CLASE_POSIBLE_DUPLICADO
            locales.setdefault(clave, set())
    for r in ingesta.listar_registros_de_ayuda(sesion):
        contacto = _leer_contacto(r, "registro_ayuda")
        if not contacto.get("telefono"):
            continue
        try:
            candidatos = seudonimo.indices_ciegos_candidatos("telefono", contacto["telefono"])
        except (seudonimo.ContactoInvalido, configuracion.ConfigInvalida):
            continue
        for indice, version in candidatos:
            clave = (_b64_texto(indice), version)
            clases.setdefault(clave, CLASE_POSIBLE_COMPLEMENTO)
            if contacto.get("negocio"):
                locales.setdefault(clave, set()).add(contacto["negocio"])
            else:
                locales.setdefault(clave, set())
    return clases, locales


def _b64_texto(valor: bytes | str) -> str:
    return valor if isinstance(valor, str) else base64.b64encode(valor).decode("ascii")
