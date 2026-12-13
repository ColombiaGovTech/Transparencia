"""Motor del puntaje de recepción previa (ADR 0007): funciones puras, sin leer ni escribir datos.

Recibe las evidencias ya reunidas de un beneficiario para un tipo de apoyo, el periodo del programa y los
parámetros vigentes, y devuelve la probabilidad con sus motivos. No conoce la base, los módulos ni la
sesión: el contrato le pasa lo que leyó y guarda lo que él calcula. El puntaje ordena y nunca excluye
(regla 8), así que aquí no existe ningún umbral.

    f = peso x certeza        P = 1 - (1 - f1) x (1 - f2) x ... x (1 - fn)
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from ...nucleo.catalogos import normalizar_tipo_apoyo
from ...nucleo.datos.protocolo import ValorInvalido

# --- CONSTANTS ------------------------------------------------------------

CLASE_ENTREGA = "entrega"
CLASE_AYUDA = "ayuda"
CLASE_COINCIDENCIA = "coincidencia"
CLASES = (CLASE_ENTREGA, CLASE_AYUDA, CLASE_COINCIDENCIA)

ESTADO_CONFIRMADA = "confirmada"
ESTADO_REPORTADA = "reportada"
ESTADO_PENDIENTE = "pendiente"
ESTADO_RECHAZADA = "rechazada"
# Delivery flow in order; a later state is more advanced (ADR 0007, point 4). "observada" goes last on purpose:
# a delivery under review stops adding, even if an older copy of the same delivery says "confirmada" (CL-4).
ORDEN_DE_ESTADOS = ("programada", "asignada", "en_camino", ESTADO_REPORTADA, ESTADO_CONFIRMADA, "observada")
RAZON_POR_ESTADO = {
    "programada": "programada",
    "asignada": "asignada",
    "en_camino": "en camino",
    "observada": "en revisión",
}
BANDAS_QUE_GENERAN_EVIDENCIA = ("muy alta", "media")

PESO_ENTREGA_CONFIRMADA = 0.95
PESO_ENTREGA_REPORTADA = 0.60
CERTEZA_MAXIMA_DE_FUENTE = 0.90
CERTEZA_DE_ENTREGA = 1.0
PREFIJO_DE_VERSION = "adr-0007"
REVISION_INICIAL = 1

ORIGEN_PROPIA = "propia"
ORIGEN_OTRA_ENTIDAD = "otra entidad"
TIPO_OTRA_ENTIDAD = "evidencia de otra entidad"
TIPO_AYUDA = "ayuda histórica"
TIPO_COINCIDENCIA = "coincidencia pendiente de revisión"
RAZON_SIN_FECHA = "sin fecha"
RAZON_FUERA_DEL_PERIODO = "fuera del periodo"
RAZON_NO_ENTREGADA = "no entregada"
RAZON_VINCULO_RECHAZADO = "vínculo rechazado"
RAZON_BANDA_BAJA = "banda baja"
RAZON_DUPLICADA = "duplicada"
RAZON_SIN_PESO = "sin peso"

DECIMALES_DEL_FACTOR = 6
DECIMALES_DEL_PORCENTAJE = 1
PORCENTAJE = 100
SIN_EVIDENCIA = 0.0
EVIDENCIA_COMPLETA = 1.0
RANGO_SIN_ORDEN = 0
PRIMER_RANGO = 1

MENSAJE_FUERA_DE_RANGO = "{nombre} debe ser un número entre 0 y 1."
MENSAJE_CERTEZA_DEBAJO_DE_LA_ENTREGA = (
    "El máximo de certeza de la fuente debe quedar por debajo del peso de una entrega confirmada: "
    "así una entrega confirmada siempre pesa más que una ayuda histórica."
)
MENSAJE_REPORTADA_SOBRE_CONFIRMADA = "Una entrega reportada no puede pesar tanto o más que una confirmada."
MENSAJE_PERIODO_INVERTIDO = "El periodo no puede terminar antes de empezar."
MENSAJE_CLASE_DESCONOCIDA = "Clase de evidencia desconocida: {clase!r}."


# --- MODELS ---------------------------------------------------------------

# Checks a value that must be a plain number from 0 to 1 (booleans and NaN are not numbers here).
def _unidad(nombre: str, valor: object) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        raise ValorInvalido(MENSAJE_FUERA_DE_RANGO.format(nombre=nombre))
    if not SIN_EVIDENCIA <= valor <= EVIDENCIA_COMPLETA:
        raise ValorInvalido(MENSAJE_FUERA_DE_RANGO.format(nombre=nombre))
    return float(valor)


# Weights and caps in force; every saved calculation records the version it used (CA-16).
@dataclass(frozen=True)
class Parametros:
    peso_entrega_confirmada: float = PESO_ENTREGA_CONFIRMADA
    peso_entrega_reportada: float = PESO_ENTREGA_REPORTADA
    certeza_maxima_de_fuente: float = CERTEZA_MAXIMA_DE_FUENTE
    revision: int = REVISION_INICIAL

    # Rejects anything outside 0 to 1 (CL-3) and any mix that would break "confirmed outweighs the rest" (CA-4).
    def __post_init__(self) -> None:
        confirmada = _unidad("El peso de una entrega confirmada", self.peso_entrega_confirmada)
        reportada = _unidad("El peso de una entrega reportada", self.peso_entrega_reportada)
        maxima = _unidad("El máximo de certeza de la fuente", self.certeza_maxima_de_fuente)
        if isinstance(self.revision, bool) or not isinstance(self.revision, int) or self.revision < REVISION_INICIAL:
            raise ValorInvalido("La revisión de los parámetros es un entero desde 1.")
        if maxima >= confirmada:
            raise ValorInvalido(MENSAJE_CERTEZA_DEBAJO_DE_LA_ENTREGA)
        if reportada >= confirmada:
            raise ValorInvalido(MENSAJE_REPORTADA_SOBRE_CONFIRMADA)

    # Label saved with each calculation, for example "adr-0007/1".
    @property
    def version(self) -> str:
        return f"{PREFIJO_DE_VERSION}/{self.revision}"

    # Same parameters with some values changed and the next revision number; validation runs again.
    def con_cambios(self, **cambios: float) -> Parametros:
        return replace(self, **cambios, revision=self.revision + 1)

    # Plain values saved next to each calculation.
    def a_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "peso_entrega_confirmada": self.peso_entrega_confirmada,
            "peso_entrega_reportada": self.peso_entrega_reportada,
            "certeza_maxima_de_fuente": self.certeza_maxima_de_fuente,
        }


PARAMETROS_INICIALES = Parametros()


# Period of a program, both ends included.
@dataclass(frozen=True)
class Periodo:
    inicio: date
    fin: date

    def __post_init__(self) -> None:
        if self.fin < self.inicio:
            raise ValorInvalido(MENSAJE_PERIODO_INVERTIDO)


# One piece of evidence of the entity itself, as the contract read it. `clave` identifies the real-world
# delivery or aid, so two copies of the same one count once.
@dataclass(frozen=True)
class Evidencia:
    clave: str
    clase: str
    fecha: date | None
    estado: str | None = None
    certeza_fuente: float | None = None
    puntaje_coincidencia: float | None = None
    banda: str | None = None
    entregada: bool = True
    archivo_origen: str | None = None


# What the engine returns: the value, how to read it, and the parameters it used.
@dataclass(frozen=True)
class Resultado:
    probabilidad: float
    porcentaje: float
    motivos: list[dict[str, Any]]
    parametros: dict[str, Any]


# A piece of evidence once weighed; `razon` is None only when it counts.
@dataclass
class _Linea:
    evidencia: Evidencia
    tipo: str
    peso: float
    certeza: float
    razon: str | None
    rango: int

    # Weight times certainty, or nothing when it does not count.
    @property
    def factor(self) -> float:
        return SIN_EVIDENCIA if self.razon else round(self.peso * self.certeza, DECIMALES_DEL_FACTOR)

    @property
    def cuenta(self) -> bool:
        return self.razon is None


# --- HELPERS --------------------------------------------------------------

# Canonical type of aid from the single catalog; a text it does not know compares as plain text (never invented).
def normalizar_tipo(texto: str) -> str:
    canonico = normalizar_tipo_apoyo(texto)
    if canonico is not None:
        return canonico
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return " ".join(sin_tildes.lower().split())


# Noisy-OR: one minus the product of what each piece of evidence leaves unexplained (no evidence gives 0).
def combinar(factores: Sequence[float]) -> float:
    resto = EVIDENCIA_COMPLETA
    for factor in factores:
        resto *= EVIDENCIA_COMPLETA - factor
    return round(min(max(EVIDENCIA_COMPLETA - resto, SIN_EVIDENCIA), EVIDENCIA_COMPLETA), DECIMALES_DEL_FACTOR)


# None when the date falls inside the period; otherwise why it does not count (CA-7).
def _razon_de_fecha(fecha: date | None, periodo: Periodo) -> str | None:
    if fecha is None:
        return RAZON_SIN_FECHA
    if not periodo.inicio <= fecha <= periodo.fin:
        return RAZON_FUERA_DEL_PERIODO
    return None


# Source certainty capped at the configured maximum, so a confirmed delivery always weighs more (CA-4).
def _peso_de_la_fuente(certeza_fuente: float | None, parametros: Parametros) -> float:
    certeza = _unidad("La certeza de la fuente", SIN_EVIDENCIA if certeza_fuente is None else certeza_fuente)
    return min(certeza, parametros.certeza_maxima_de_fuente)


# Weighs a delivery: only confirmed and reported ones add (CA-3, CL-4).
def _linea_de_entrega(e: Evidencia, periodo: Periodo, parametros: Parametros) -> _Linea:
    estado = e.estado or ""
    pesos = {ESTADO_CONFIRMADA: parametros.peso_entrega_confirmada, ESTADO_REPORTADA: parametros.peso_entrega_reportada}
    rango = PRIMER_RANGO + ORDEN_DE_ESTADOS.index(estado) if estado in ORDEN_DE_ESTADOS else RANGO_SIN_ORDEN
    razon = RAZON_POR_ESTADO.get(estado) or _razon_de_fecha(e.fecha, periodo)
    return _Linea(e, f"entrega {estado.replace('_', ' ')}", pesos.get(estado, SIN_EVIDENCIA), CERTEZA_DE_ENTREGA, razon, rango)


# Weighs a linked historical aid: its weight is the source certainty and it is fully this person's.
def _linea_de_ayuda(e: Evidencia, periodo: Periodo, parametros: Parametros) -> _Linea:
    razon = _razon_de_fecha(e.fecha, periodo) or (None if e.entregada else RAZON_NO_ENTREGADA)
    return _Linea(e, TIPO_AYUDA, _peso_de_la_fuente(e.certeza_fuente, parametros), CERTEZA_DE_ENTREGA, razon, RANGO_SIN_ORDEN)


# Weighs a match: pending ones count by their match score, confirmed ones fully, rejected ones never (CA-5, CA-19).
def _linea_de_coincidencia(e: Evidencia, periodo: Periodo, parametros: Parametros) -> _Linea:
    peso = _peso_de_la_fuente(e.certeza_fuente, parametros)
    if e.estado == ESTADO_RECHAZADA:
        return _Linea(e, TIPO_COINCIDENCIA, peso, SIN_EVIDENCIA, RAZON_VINCULO_RECHAZADO, RANGO_SIN_ORDEN)
    if e.estado == ESTADO_CONFIRMADA:
        return _Linea(e, TIPO_AYUDA, peso, EVIDENCIA_COMPLETA, _razon_de_fecha(e.fecha, periodo), RANGO_SIN_ORDEN)
    certeza = _unidad("El puntaje de coincidencia", SIN_EVIDENCIA if e.puntaje_coincidencia is None else e.puntaje_coincidencia)
    sin_banda = None if e.banda in BANDAS_QUE_GENERAN_EVIDENCIA else RAZON_BANDA_BAJA
    return _Linea(e, TIPO_COINCIDENCIA, peso, certeza, _razon_de_fecha(e.fecha, periodo) or sin_banda, RANGO_SIN_ORDEN)


# Weighs one piece of evidence by its class; an unknown class is a programming error, never a silent zero.
def _pesar(e: Evidencia, periodo: Periodo, parametros: Parametros) -> _Linea:
    if e.clase == CLASE_ENTREGA:
        linea = _linea_de_entrega(e, periodo, parametros)
    elif e.clase == CLASE_AYUDA:
        linea = _linea_de_ayuda(e, periodo, parametros)
    elif e.clase == CLASE_COINCIDENCIA:
        linea = _linea_de_coincidencia(e, periodo, parametros)
    else:
        raise ValorInvalido(MENSAJE_CLASE_DESCONOCIDA.format(clase=e.clase))
    # A line with no reason and no weight would count for nothing and explain nothing: say so.
    if linea.razon is None and round(linea.peso * linea.certeza, DECIMALES_DEL_FACTOR) <= SIN_EVIDENCIA:
        linea.razon = RAZON_SIN_PESO
    return linea


# Fixed order for ties, so the result never depends on the order the evidence arrived in (CA-11).
def _orden_estable(linea: _Linea) -> tuple[str, str, str, str]:
    e = linea.evidencia
    return (linea.tipo, e.fecha.isoformat() if e.fecha else "", e.archivo_origen or "", e.clave)


# Keeps one line per delivery or aid with its most advanced state; the others become duplicates (CA-8).
def _una_por_clave(lineas: list[_Linea]) -> list[_Linea]:
    grupos: dict[str, list[_Linea]] = {}
    for linea in lineas:
        grupos.setdefault(linea.evidencia.clave, []).append(linea)
    vigentes: list[_Linea] = []
    for grupo in grupos.values():
        ganadora = min(grupo, key=lambda x: (-x.rango, -x.factor, _orden_estable(x)))
        for linea in grupo:
            if linea is not ganadora:
                linea.razon = RAZON_DUPLICADA
        vigentes.extend(grupo)
    return vigentes


# Two records of the same aid (same person, type, entity and date) count once, the one with the larger factor (CA-9).
def _una_por_fecha(lineas: list[_Linea]) -> None:
    vistas: set[date] = set()
    for linea in sorted((x for x in lineas if x.cuenta), key=lambda x: (-x.factor, _orden_estable(x))):
        fecha = linea.evidencia.fecha
        if fecha in vistas:
            linea.razon = RAZON_DUPLICADA
        elif fecha is not None:
            vistas.add(fecha)


# The line the entity sees for a piece of its own evidence (CA-12).
def _motivo(linea: _Linea) -> dict[str, Any]:
    e = linea.evidencia
    return {
        "origen": ORIGEN_PROPIA,
        "tipo": linea.tipo,
        "archivo_origen": e.archivo_origen,
        "fecha": e.fecha.isoformat() if e.fecha else None,
        "peso": linea.peso,
        "certeza": linea.certeza,
        "factor": linea.factor,
        "cuenta": linea.cuenta,
        "razon": linea.razon,
    }


# --- MAIN -----------------------------------------------------------------

# Probability of prior receipt from the entity's own evidence and the combined factor of other entities.
def calcular_puntaje(
    evidencias: Sequence[Evidencia],
    *,
    periodo: Periodo,
    parametros: Parametros = PARAMETROS_INICIALES,
    factor_ajeno: float = SIN_EVIDENCIA,
) -> Resultado:
    # 1. Weigh each piece of evidence; the period and the delivery state decide whether it can count.
    #    The same evidence received twice is one (a repeated event must not change the result, CA-11).
    lineas = [_pesar(e, periodo, parametros) for e in dict.fromkeys(evidencias)]
    # 2. The same delivery or aid counts once, and so do two records of the same aid on the same date.
    lineas = _una_por_clave(lineas)
    _una_por_fecha(lineas)
    # 3. Own lines that count go first, from the largest factor, with the running score of the own lines.
    cuentan = sorted((x for x in lineas if x.cuenta), key=lambda x: (-x.factor, _orden_estable(x)))
    motivos: list[dict[str, Any]] = []
    acumulado: list[float] = []
    for linea in cuentan:
        acumulado.append(linea.factor)
        motivos.append({**_motivo(linea), "acumulado": combinar(acumulado)})
    # 4. Other entities add to the total but show as one line with no detail (rule 5); then what does not count.
    ajeno = _unidad("El factor de otras entidades", factor_ajeno)
    if ajeno > SIN_EVIDENCIA:
        motivos.append({"origen": ORIGEN_OTRA_ENTIDAD, "tipo": TIPO_OTRA_ENTIDAD, "cuenta": True})
    motivos.extend(_motivo(x) for x in sorted((x for x in lineas if not x.cuenta), key=_orden_estable))
    # 5. Combine every factor that counts as independent causes.
    probabilidad = combinar([*(x.factor for x in cuentan), *([ajeno] if ajeno > SIN_EVIDENCIA else [])])
    return Resultado(
        probabilidad=probabilidad,
        porcentaje=round(probabilidad * PORCENTAJE, DECIMALES_DEL_PORCENTAJE),
        motivos=motivos,
        parametros=parametros.a_dict(),
    )
