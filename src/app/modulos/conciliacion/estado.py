"""Estado de la conciliación que hoy no tiene tabla: umbrales por organización y resoluciones.

PENDIENTE-REVISION: el issue 16 necesita las tablas `coincidencia` (par, puntaje, motivos, estado,
quién resolvió y cuándo) y `umbral_conciliacion` (por organización, con su historial). Crearlas exige
una migración, su registro en `nucleo/datos/esquema.py`, la semilla y las políticas, que son del
carril 1. Mientras tanto el estado vive donde la simulación guarda el suyo (`nucleo.simulacion`), en
el mismo diccionario de las coincidencias rechazadas, con una clave por tipo de dato. Se pierde al
reiniciar, no se comparte entre procesos y no viaja con la transacción de la sesión: las funciones del
contrato lo deshacen si fallan antes de devolver, pero no si la sesión se revierte después. Las pruebas
lo limpian en cada caso. Al llegar las tablas solo cambia este archivo.
"""

from __future__ import annotations

from typing import Any

from ...nucleo import simulacion
from .motor import Umbrales

# --- CONSTANTS ------------------------------------------------------------

PREFIJO_UMBRAL = "umbral|"
PREFIJO_RESOLUCION = "resolucion|"
RECHAZADA = "rechazada"
CONFIRMADA = "confirmada"


# --- HELPERS --------------------------------------------------------------

# Copy of a stored record, so callers never mutate the shared state.
def _copia(registro: dict[str, Any] | None) -> dict[str, Any] | None:
    return None if registro is None else dict(registro)


# One resolution per pair AND per fingerprint: rejecting the same pair with other values keeps the first rejection.
def _clave_de_resolucion(coincidencia_id: str, huella: str) -> str:
    return f"{PREFIJO_RESOLUCION}{coincidencia_id}|{huella}"


# Puts a record back (or removes it when there was none), used to undo a change that failed halfway.
def _restaurar(clave: str, previo: dict[str, Any] | None) -> None:
    with simulacion.lock:
        if previo is None:
            simulacion.coincidencias_rechazadas.pop(clave, None)
        else:
            simulacion.coincidencias_rechazadas[clave] = previo


# --- MAIN -----------------------------------------------------------------

# Thresholds in force for an organization; the initial values when nobody has changed them.
def umbrales_de(organizacion_id: str) -> Umbrales:
    with simulacion.lock:
        guardado = _copia(simulacion.coincidencias_rechazadas.get(PREFIJO_UMBRAL + organizacion_id))
    if guardado is None:
        return Umbrales()
    return Umbrales(muy_alta=guardado["muy_alta"], media=guardado["media"])


# Saves the thresholds of an organization and returns what was there before.
def fijar_umbrales(organizacion_id: str, umbrales: Umbrales, *, por: str, en: str) -> dict[str, Any] | None:
    clave = PREFIJO_UMBRAL + organizacion_id
    nuevo = {"muy_alta": umbrales.muy_alta, "media": umbrales.media, "por": por, "en": en}
    with simulacion.lock:
        previo = _copia(simulacion.coincidencias_rechazadas.get(clave))
        simulacion.coincidencias_rechazadas[clave] = nuevo
    return previo


# Undoes `fijar_umbrales` with what it returned.
def restaurar_umbrales(organizacion_id: str, previo: dict[str, Any] | None) -> None:
    _restaurar(PREFIJO_UMBRAL + organizacion_id, previo)


# The confirmation saved for a match (who and when), or None; the first one wins, whatever the fingerprint.
def confirmacion_de(coincidencia_id: str) -> dict[str, Any] | None:
    prefijo = f"{PREFIJO_RESOLUCION}{coincidencia_id}|"
    with simulacion.lock:
        guardadas = [
            dict(valor) for clave, valor in simulacion.coincidencias_rechazadas.items()
            if clave.startswith(prefijo) and valor.get("resolucion") == CONFIRMADA
        ]
    return min(guardadas, key=lambda valor: valor["en"]) if guardadas else None


# Saves the resolution of a match and returns what was there for the same fingerprint before.
def guardar_resolucion(coincidencia_id: str, resolucion: dict[str, Any]) -> dict[str, Any] | None:
    clave = _clave_de_resolucion(coincidencia_id, resolucion["huella"])
    with simulacion.lock:
        previo = _copia(simulacion.coincidencias_rechazadas.get(clave))
        simulacion.coincidencias_rechazadas[clave] = dict(resolucion)
    return previo


# Undoes `guardar_resolucion` with what it returned.
def restaurar_resolucion(coincidencia_id: str, huella: str, previo: dict[str, Any] | None) -> None:
    _restaurar(_clave_de_resolucion(coincidencia_id, huella), previo)


# Rejections of an organization by fingerprint, so a re-imported pair with the same values stays rejected (CL-10); the first rejection wins.
def rechazos_de(organizacion_id: str) -> dict[str, dict[str, Any]]:
    with simulacion.lock:
        guardados = [
            dict(valor) for clave, valor in simulacion.coincidencias_rechazadas.items()
            if clave.startswith(PREFIJO_RESOLUCION)
            and valor.get("resolucion") == RECHAZADA
            and valor.get("organizacion_id") == organizacion_id
        ]
    return {valor["huella"]: valor for valor in sorted(guardados, key=lambda v: v["en"], reverse=True)}
