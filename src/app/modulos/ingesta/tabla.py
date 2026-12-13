"""Resultado común de los lectores de CSV y XLSX."""

from __future__ import annotations

from dataclasses import dataclass, field


# Tabla leída de un archivo: filas de texto, hojas disponibles y filas con fórmula sin valor guardado.
@dataclass(frozen=True)
class TablaLeida:
    filas: list[list[str]]
    hojas: list[str] = field(default_factory=list)
    hoja: str | None = None
    filas_con_formula_sin_valor: frozenset[int] = frozenset()
    requiere_elegir_hoja: bool = False
