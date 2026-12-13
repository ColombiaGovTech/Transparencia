"""Asistencia del modelo de lenguaje al mapeo: interfaz, tope de costo y respaldo por reglas.

El modelo solo recibe el texto de `solicitud_al_modelo` (encabezados, catálogo y formas de
celda). Su respuesta es una sugerencia: llena columnas que las reglas dejaron sin mapear y una
persona confirma todo el mapeo. Sin modelo, con el modelo caído o sin presupuesto, el mapeo
sigue solo con reglas (ADR 0003 y 0011).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, replace
from typing import Protocol

from .mapeo import CAMPOS_POR_NOMBRE, AsignacionDeColumna, PropuestaDeMapeo, proponer_mapeo
from .solicitud_al_modelo import construir_solicitud

log = logging.getLogger(__name__)

# --- CONSTANTS ------------------------------------------------------------

ORIGEN_MODELO = "modelo"
# A model suggestion never counts as more certain than the rules threshold: a person confirms it.
CERTEZA_SUGERENCIA_DEL_MODELO = 0.60
COSTO_MINIMO = 0.0

ESTADO_SOLO_REGLAS = "solo_reglas"
ESTADO_ASISTIDO = "asistido"
ESTADO_PARCIAL = "parcial"
ESTADO_PAUSADO_POR_COSTO = "pausado_por_costo"

MENSAJE_PARCIAL = (
    "El asistente de IA no respondió. La propuesta se hizo solo con reglas y puede estar incompleta; "
    "el archivo se conserva y puede asignar a mano las columnas sin mapear."
)
MENSAJE_PAUSA_POR_COSTO = (
    "Se alcanzó el límite de costo de IA de esta importación ({gastado:.2f} de {limite:.2f} USD). "
    "Puede retomar con un límite mayor o continuar solo con reglas; lo ya procesado se conserva."
)
MENSAJE_LIMITE_INVALIDO = "El límite de costo debe ser un número mayor o igual a cero."
MENSAJE_LIMITE_NO_MAYOR = "Para retomar, el nuevo límite de costo debe ser mayor que el anterior."
MENSAJE_AVISO_PROVEEDOR = (
    "Para proponer el mapeo, los encabezados, los catálogos de TRAZA y la forma de las celdas "
    "(no sus valores) se envían a {proveedor}, que los procesa en {pais}."
)


# --- MODELS ---------------------------------------------------------------

# The model's raw answer: a field name (or None) per column index, and what the call cost.
@dataclass(frozen=True)
class RespuestaDelModelo:
    asignaciones: dict[int, str | None]
    costo_usd: float


# Any language model that can propose a column mapping from the safe request text.
class ModeloDeExtraccion(Protocol):
    proveedor: str
    pais: str

    # Estimates the cost of a request before sending it, so the budget is checked first.
    def costo_estimado(self, solicitud: str) -> float: ...

    # Proposes a field per column from the safe request text; may raise on failure or timeout.
    def proponer_mapeo(self, solicitud: str) -> RespuestaDelModelo: ...


# Per-import AI budget: what was spent, the limit, and whether the person chose rules only.
@dataclass(frozen=True)
class ControlDeCosto:
    limite_usd: float
    gastado_usd: float = COSTO_MINIMO
    solo_reglas: bool = False

    # Rejects negative or non-numeric limits, so a typo never means "unlimited".
    def __post_init__(self) -> None:
        for valor in (self.limite_usd, self.gastado_usd):
            if isinstance(valor, bool) or not isinstance(valor, (int, float)) or math.isnan(valor) or valor < COSTO_MINIMO:
                raise ValueError(MENSAJE_LIMITE_INVALIDO)

    # True when a call of this estimated cost fits in what is left of the budget.
    def permite(self, costo_usd: float) -> bool:
        return not self.solo_reglas and self.gastado_usd + max(costo_usd, COSTO_MINIMO) <= self.limite_usd

    # Adds the real cost of a finished call.
    def con_gasto(self, costo_usd: float) -> ControlDeCosto:
        return replace(self, gastado_usd=self.gastado_usd + max(costo_usd, COSTO_MINIMO))

    # Resumes with a larger limit, keeping what was already spent.
    def con_limite(self, nuevo_limite_usd: float) -> ControlDeCosto:
        if not nuevo_limite_usd > self.limite_usd:
            raise ValueError(MENSAJE_LIMITE_NO_MAYOR)
        return replace(self, limite_usd=nuevo_limite_usd, solo_reglas=False)

    # Resumes without the model: no more AI spending for this import.
    def con_solo_reglas(self) -> ControlDeCosto:
        return replace(self, solo_reglas=True)


# Mapping proposal plus how it was produced and the notice the person must see, if any.
@dataclass(frozen=True)
class MapeoAsistido:
    propuesta: PropuestaDeMapeo
    estado: str
    control: ControlDeCosto | None = None
    aviso: str | None = None


# --- HELPERS --------------------------------------------------------------

# Keeps only answers that name an existing column and a TRAZA field; anything else is dropped.
def _asignaciones_validas(respuesta: object, columnas: int) -> dict[int, str]:
    asignaciones = getattr(respuesta, "asignaciones", None)
    if not isinstance(asignaciones, dict):
        return {}
    validas: dict[int, str] = {}
    for columna, campo in asignaciones.items():
        # 1. Schema check: int column in range, known field name; None means the model abstains.
        if isinstance(columna, bool) or not isinstance(columna, int) or not 0 <= columna < columnas:
            continue
        if isinstance(campo, str) and campo in CAMPOS_POR_NOMBRE:
            validas[columna] = campo
    return validas


# Cost reported by the provider, or the estimate when the report is missing or not a valid number.
def _costo_real(respuesta: object, estimado: float) -> float:
    reportado = getattr(respuesta, "costo_usd", None)
    if isinstance(reportado, bool) or not isinstance(reportado, (int, float)) or math.isnan(reportado) or reportado < COSTO_MINIMO:
        return estimado
    return float(reportado)


# Fills only the columns the rules left unmapped, never overriding rules or creating conflicts.
def _mezclar(reglas: PropuestaDeMapeo, sugerencias: dict[int, str]) -> PropuestaDeMapeo:
    ocupados = {asignacion.campo for asignacion in reglas.asignaciones if asignacion.campo}
    nuevas: list[AsignacionDeColumna] = []
    for asignacion in reglas.asignaciones:
        campo = sugerencias.get(asignacion.columna)
        # 1. A rule mapping stays; a model suggestion only fills a gap with a field nobody holds.
        if asignacion.campo is None and campo and campo not in ocupados:
            ocupados.add(campo)
            nuevas.append(replace(asignacion, campo=campo, certeza=CERTEZA_SUGERENCIA_DEL_MODELO, origen=ORIGEN_MODELO))
        else:
            nuevas.append(asignacion)
    return PropuestaDeMapeo(tuple(nuevas))


# --- MAIN -----------------------------------------------------------------

# Notice shown on the upload screen before sending anything; None when the AI capability is off.
def aviso_de_proveedor(modelo: ModeloDeExtraccion | None) -> str | None:
    if modelo is None:
        return None
    return MENSAJE_AVISO_PROVEEDOR.format(proveedor=modelo.proveedor, pais=modelo.pais)


# Proposes the mapping with rules and, when allowed, asks the model to fill the gaps.
def proponer_mapeo_asistido(
    encabezados: list[str],
    filas: list[list[str]],
    modelo: ModeloDeExtraccion | None,
    control: ControlDeCosto | None,
) -> MapeoAsistido:
    # 1. Rules always run first: they are the fallback for every path below.
    reglas = proponer_mapeo(encabezados, filas)
    if modelo is None or control is None or control.solo_reglas:
        return MapeoAsistido(reglas, ESTADO_SOLO_REGLAS, control)
    # 2. Only the safe text leaves the server; check the budget before sending it.
    solicitud = construir_solicitud(encabezados, filas)
    estimado = modelo.costo_estimado(solicitud)
    if not control.permite(estimado):
        aviso = MENSAJE_PAUSA_POR_COSTO.format(gastado=control.gastado_usd, limite=control.limite_usd)
        return MapeoAsistido(reglas, ESTADO_PAUSADO_POR_COSTO, control, aviso)
    # 3. Any failure of the provider (error, timeout, bad payload) degrades to rules, never breaks the import.
    try:
        respuesta = modelo.proponer_mapeo(solicitud)
    except Exception as error:  # noqa: BLE001 - a provider failure must never stop the import
        log.warning("El modelo de extracción falló (%s); se sigue con reglas.", type(error).__name__)
        return MapeoAsistido(reglas, ESTADO_PARCIAL, control, MENSAJE_PARCIAL)
    control = control.con_gasto(_costo_real(respuesta, estimado))
    sugerencias = _asignaciones_validas(respuesta, len(encabezados))
    return MapeoAsistido(_mezclar(reglas, sugerencias), ESTADO_ASISTIDO, control)
