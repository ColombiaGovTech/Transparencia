"""Validación de filas normalizadas: motivos, duplicados, certeza y conteos."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .normalizacion import FilaNormalizada

# --- CONSTANTS ------------------------------------------------------------

CERTEZA_MAXIMA = 0.90
PENALIZACION_FILA_POR_REVISAR = 0.20
CERTEZA_MINIMA = 0.0
CANTIDAD_UNIDAD = 1
LIMITE_CERTEZA_CONFIGURADO = 1.0
CAMPOS_OBLIGATORIOS = (("ciudad", "Falta la ciudad."), ("tipo_apoyo", "Falta el tipo de apoyo."))
ESTADO_LISTA = "lista"
ESTADO_POR_REVISAR = "por_revisar"
ESTADO_EXCLUIDA = "excluida"
MOTIVO_FORMULA_SIN_VALOR = "Una celda tenía una fórmula sin valor guardado; revise la fila."
MENSAJE_CERTEZA_INVALIDA = "La certeza de la fuente debe ser un número entre 0 y 1, sin valor por defecto."


# --- MODELS ---------------------------------------------------------------

# A row validated by the rules with its status, reasons, and confidence.
@dataclass
class FilaValidada:
    fila: FilaNormalizada
    estado: str
    motivos: list[str] = field(default_factory=list)
    certeza: float = CERTEZA_MINIMA


# File quality report with rows and status counts.
@dataclass
class InformeDeCalidad:
    filas: list[FilaValidada]

    # Counts rows with the requested status.
    def contar(self, estado: str) -> int:
        return sum(CANTIDAD_UNIDAD for fila in self.filas if fila.estado == estado)

    # Returns only ready rows; rows needing review await correction or exclusion.
    @property
    def guardables(self) -> list[FilaValidada]:
        return [fila for fila in self.filas if fila.estado == ESTADO_LISTA]


# --- MAIN -----------------------------------------------------------------

# Rejects missing or out-of-range confidence and caps valid values at the configured maximum.
def validar_certeza(certeza_fuente: float | None) -> float:
    # 1. No default value: a missing certainty is an error, never a silent 1.0.
    if certeza_fuente is None or isinstance(certeza_fuente, bool) or not isinstance(certeza_fuente, (int, float)):
        raise ValueError(MENSAJE_CERTEZA_INVALIDA)
    if math.isnan(certeza_fuente) or not CERTEZA_MINIMA <= certeza_fuente <= LIMITE_CERTEZA_CONFIGURADO:
        raise ValueError(MENSAJE_CERTEZA_INVALIDA)
    # 2. An imported file is never as sure as a delivery confirmed in person, so we cap it.
    return min(float(certeza_fuente), CERTEZA_MAXIMA)


# Checks row issues, identical duplicates, and per-row confidence.
def validar_filas(
    filas: list[FilaNormalizada],
    certeza_fuente: float | None,
    filas_con_formula_sin_valor: frozenset[int] = frozenset(),
    vistas: dict[str, int] | None = None,
) -> InformeDeCalidad:
    certeza_base = validar_certeza(certeza_fuente)
    # 0. The worker passes the same dict to every part, so a duplicate across parts is still caught.
    vistas = {} if vistas is None else vistas
    validadas = []
    for posicion, fila in enumerate(filas):
        motivos = list(fila.problemas)
        # 1. Required fields: a row without city or support type cannot be saved.
        for campo, motivo in CAMPOS_OBLIGATORIOS:
            if campo not in fila.valores:
                motivos.append(motivo)
        # 2. A formula with no cached value left an empty cell the person must check.
        if posicion in filas_con_formula_sin_valor:
            motivos.append(MOTIVO_FORMULA_SIN_VALOR)
        # 3. Identical rows after normalizing are excluded, keeping the first one.
        clave = repr(sorted(fila.valores.items()))
        if fila.valores and clave in vistas:
            validadas.append(
                FilaValidada(fila, ESTADO_EXCLUIDA, [f"Duplicada de la fila {vistas[clave]}."], CERTEZA_MINIMA)
            )
            continue
        vistas.setdefault(clave, fila.indice)
        # 4. Rows with reasons wait for review and get a lower certainty.
        if motivos:
            validadas.append(
                FilaValidada(
                    fila, ESTADO_POR_REVISAR, motivos, max(certeza_base - PENALIZACION_FILA_POR_REVISAR, CERTEZA_MINIMA)
                )
            )
        else:
            validadas.append(FilaValidada(fila, ESTADO_LISTA, [], certeza_base))
    return InformeDeCalidad(validadas)
