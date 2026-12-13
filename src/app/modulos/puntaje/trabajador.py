"""Proceso trabajador del puntaje: atiende la cola de recálculos sin bloquear las peticiones (CL-5).

Una importación grande o un cambio de parámetros afecta a muchos beneficiarios. La petición solo anota
(`historial.encolar`) y este proceso calcula por lotes, con una sesión de entidad de la organización que
corresponde a cada entrada. Mientras no termina, cada fila guardada conserva la versión de parámetros con
la que se calculó (CA-16). Hoy se invoca a mano o desde una prueba; el servicio que lo corre periódicamente
es del carril de infraestructura.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from uuid import UUID

from ...nucleo import datos
from ...nucleo.claims import ROL_ENTIDAD, Claims
from ...nucleo.datos.protocolo import Fila, NoEncontrado, Sesion
from ..conciliacion import contrato as conciliacion
from ..entregas import contrato as entregas
from ..identidad import contrato as identidad
from ..ingesta import contrato as ingesta
from . import calculo, historial, motor

log = logging.getLogger("traza.puntaje")

# --- CONSTANTS ------------------------------------------------------------

LOTE_POR_DEFECTO = 100
MENSAJE_ENTREGA_SIN_DUENO = "La entrega no existe o la sesión no puede verla."
MENSAJE_COINCIDENCIA_SIN_DUENO = "La coincidencia no existe o la sesión no puede verla."
MENSAJE_PROGRAMA_SIN_DUENO = "El programa no existe o la sesión no puede verlo."
# Beyond this many people with aid records the owner of a match is looked up by the worker, not inside the request.
LIMITE_EN_LINEA = 25


# --- MODELS ---------------------------------------------------------------

# What one pass did: recalculated beneficiaries, entries expanded into beneficiaries, retried and given up.
@dataclass(frozen=True)
class ResumenDeLote:
    recalculados: int = 0
    expandidos: int = 0
    reintentados: int = 0
    descartados: int = 0


# --- HELPERS --------------------------------------------------------------

# Beneficiaries an import can have changed: those it linked and those it matched, in any state.
def beneficiarios_de_importacion(sesion: Sesion, importacion_id: UUID) -> set[str]:
    ids = {c["beneficiario_id"] for c in conciliacion.buscar_coincidencias(sesion, importacion_id)}
    ids |= {r["beneficiario_id"] for r in ingesta.registros_de_importacion(sesion, importacion_id) if r["beneficiario_id"]}
    return ids


# Beneficiaries with a saved score of the program's type of aid. A saved row keeps only the first program that
# shares its type and period, so matching by program would miss the others; recalculating a person is complete
# anyway (one row per program) and repeating it changes nothing.
def beneficiarios_de_programa(sesion: Sesion, organizacion_id: str, programa_id: str) -> set[str]:
    programa = entregas.obtener_programa(sesion, programa_id)
    if programa is None:
        raise NoEncontrado(MENSAJE_PROGRAMA_SIN_DUENO)
    tipo = motor.normalizar_tipo(programa["tipo_apoyo"])
    return {
        c.beneficiario_id for c in historial.ultimos_calculos()
        if c.organizacion_id == organizacion_id and (c.programa_id == programa_id or c.tipo_apoyo == tipo)
    }


# People who can own a match: those whose document matches some aid record. Each one costs a pass over the records.
def candidatos_de_coincidencia(sesion: Sesion) -> list[Fila]:
    en_registros = {
        (r["seudonimo_documento"], r["version_llave"]) for r in ingesta.listar_registros_de_ayuda(sesion)
        if r["seudonimo_documento"] is not None
    }
    return [b for b in identidad.listar_beneficiarios(sesion) if (b["seudonimo_documento"], b["version_llave"]) in en_registros]


# True when finding the owner of a match is too much work for the request that resolved it (CL-5).
def es_pesada_la_busqueda(sesion: Sesion) -> bool:
    return len(candidatos_de_coincidencia(sesion)) > LIMITE_EN_LINEA


# Beneficiary a match belongs to: only people whose document matches some aid record can have one.
def beneficiario_de_coincidencia(sesion: Sesion, coincidencia_id: UUID) -> UUID:
    for b in candidatos_de_coincidencia(sesion):
        if any(c["id"] == str(coincidencia_id) for c in conciliacion.coincidencias_de(sesion, UUID(b["id"]))):
            return UUID(b["id"])
    raise NoEncontrado(MENSAJE_COINCIDENCIA_SIN_DUENO)


# Beneficiary of a delivery, including a cancelled one: its evidence stops counting and the score must follow.
def beneficiario_de_entrega(sesion: Sesion, entrega_id: UUID) -> UUID:
    for e in entregas.listar_entregas(sesion, incluir_anuladas=True):
        if e["id"] == str(entrega_id):
            return UUID(e["beneficiario_id"])
    raise NoEncontrado(MENSAJE_ENTREGA_SIN_DUENO)


# Puts a failed entry back with one more attempt, or reports that it was given up; nothing fails in silence.
def _reintentar(p: historial.Pendiente, motivo: BaseException) -> bool:
    if p.intentos + 1 >= historial.INTENTOS_MAXIMOS:
        log.error("Puntaje: se descarta %s %s tras %s intentos: %s", p.clase, p.referencia, p.intentos + 1, motivo)
        return False
    log.warning("Puntaje: falló %s %s (%s); se reintenta.", p.clase, p.referencia, motivo)
    historial.encolar(replace(p, intentos=p.intentos + 1))
    return True


# --- MAIN -----------------------------------------------------------------

# Attends one entry with the given session; returns the beneficiaries recalculated and the entries it expanded into.
def atender(sesion: Sesion, p: historial.Pendiente) -> tuple[int, int]:
    # 1. A person, or the owner of a delivery or of a match: recalculate them from all current evidence.
    if p.clase in (historial.CLASE_BENEFICIARIO, historial.CLASE_ENTREGA, historial.CLASE_COINCIDENCIA):
        if p.clase == historial.CLASE_ENTREGA:
            beneficiario = beneficiario_de_entrega(sesion, UUID(p.referencia))
        elif p.clase == historial.CLASE_COINCIDENCIA:
            beneficiario = beneficiario_de_coincidencia(sesion, UUID(p.referencia))
        else:
            beneficiario = UUID(p.referencia)
        calculo.recalcular_y_guardar(sesion, beneficiario, p.causa)
        return 1, 0
    # 2. An import or a program touches many people: queue each one so every pass stays within its batch.
    if p.clase == historial.CLASE_IMPORTACION:
        afectados = beneficiarios_de_importacion(sesion, UUID(p.referencia))
    else:
        afectados = beneficiarios_de_programa(sesion, p.organizacion_id, p.referencia)
    for b in sorted(afectados):
        historial.encolar(historial.Pendiente(p.organizacion_id, historial.CLASE_BENEFICIARIO, b, p.causa))
    return 0, len(afectados)


# Takes up to `maximo` entries from the queue and attends them, each with a session of its own organization.
def procesar_pendientes(maximo: int = LOTE_POR_DEFECTO) -> ResumenDeLote:
    recalculados = expandidos = reintentados = descartados = 0
    for p in historial.tomar(maximo):
        try:
            with datos.sesion(Claims(usuario_id=None, organizacion_id=UUID(p.organizacion_id), rol=ROL_ENTIDAD)) as sesion:
                hechos, nuevos = atender(sesion, p)
        except Exception as exc:  # one bad entry must not stop the rest of the queue
            if _reintentar(p, exc):
                reintentados += 1
            else:
                descartados += 1
            continue
        recalculados += hechos
        expandidos += nuevos
    return ResumenDeLote(recalculados, expandidos, reintentados, descartados)
