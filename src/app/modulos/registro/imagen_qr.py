"""Imagen del QR en SVG (#24), detrás de una interfaz.

El issue prevé generarla en el servidor con `segno`, incrustada en la página y con un margen de
4 módulos. PENDIENTE-REVISION: agregar esa dependencia espera visto bueno; mientras tanto el
generador por omisión no produce imagen y la interfaz muestra el código de 26 caracteres. Al
aprobarla, basta registrar el generador real con `usar_generador`.
"""

from __future__ import annotations

from collections.abc import Callable

GeneradorSvg = Callable[[str], "str | None"]


def _sin_generador(codigo: str) -> str | None:
    return None


_generador: GeneradorSvg = _sin_generador


def usar_generador(generador: GeneradorSvg | None) -> None:
    """Fija el generador de SVG; None vuelve al que no produce imagen."""
    global _generador
    _generador = _sin_generador if generador is None else generador


def svg_del_codigo(codigo: str) -> str | None:
    """El SVG del QR, o None si no hay generador o lo que devuelve no es un SVG."""
    svg = _generador(codigo)
    if not isinstance(svg, str) or not svg.lstrip().startswith("<svg"):
        return None
    return svg
