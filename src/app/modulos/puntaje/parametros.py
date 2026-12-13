"""Parámetros vigentes del puntaje: pesos y máximo de certeza de la fuente (ADR 0007, punto 3).

Son configuración del sistema que fija el equipo, no algo que cambie una entidad: por eso este archivo no
está en el contrato. Hoy viven en memoria del proceso con los valores iniciales; el núcleo los leerá de
`appsettings.json` cuando exista su sección. Un cambio se valida (CL-3), sube la revisión (la versión que
queda guardada con cada recálculo) y encola el recálculo de los puntajes ya guardados (CA-16).
"""

from __future__ import annotations

import threading

from . import historial, motor

# --- CONSTANTS ------------------------------------------------------------

CAMPOS_CONFIGURABLES = ("peso_entrega_confirmada", "peso_entrega_reportada", "certeza_maxima_de_fuente")

# --- HELPERS --------------------------------------------------------------

_candado = threading.Lock()
_vigentes = motor.PARAMETROS_INICIALES


# --- MAIN -----------------------------------------------------------------

# Parameters every new calculation uses.
def vigentes() -> motor.Parametros:
    with _candado:
        return _vigentes


# Changes the weights or the cap, queues the affected scores, and returns the new parameters.
def configurar(**cambios: float) -> motor.Parametros:
    global _vigentes
    # 1. Only the three known values can change; anything else is a mistake, not a silent no-op.
    desconocidos = set(cambios) - set(CAMPOS_CONFIGURABLES)
    if desconocidos:
        raise TypeError(f"Parámetro desconocido: {', '.join(sorted(desconocidos))}.")
    with _candado:
        # 2. Validation lives in `Parametros`: a value outside 0 to 1 or a mix that breaks CA-4 is rejected here.
        nuevos = _vigentes.con_cambios(**cambios)
        if all(getattr(nuevos, c) == getattr(_vigentes, c) for c in CAMPOS_CONFIGURABLES):
            return _vigentes
        _vigentes = nuevos
    # 3. Every saved score was computed with the old version: the worker recalculates them, the request does not wait.
    for calculo in historial.ultimos_calculos():
        if calculo.parametros.get("version") != nuevos.version:
            historial.encolar(historial.Pendiente(
                calculo.organizacion_id, historial.CLASE_BENEFICIARIO, calculo.beneficiario_id,
                historial.CAUSA_CAMBIO_DE_PARAMETROS,
            ))
    return nuevos


# Back to the initial values. Only for tests and reloads.
def restablecer() -> None:
    global _vigentes
    with _candado:
        _vigentes = motor.PARAMETROS_INICIALES
