"""Imagen del QR en SVG (#24), generada en el servidor con `segno`.

`segno==1.6.6` (Python puro, licencia BSD-3-Clause, https://pypi.org/project/segno/) genera un
SVG ligero incrustado directamente en el HTML (sin JavaScript ni URL de imagen aparte) con un
margen de 4 módulos (`border=4`), codificando únicamente el identificador opaco de 26 caracteres
en modo alfanumérico (CA-2, CA-9, CA-12, CL-5).
"""

from __future__ import annotations

from collections.abc import Callable

import segno

MARGEN_MODULOS = 4
ESCALA_SVG = 6

GeneradorSvg = Callable[[str], "str | None"]


def generar_svg_segno(codigo: str) -> str | None:
    """Genera el SVG incrustable de un código QR opaco con margen de 4 módulos."""
    limpio = (codigo or "").strip().upper()
    if not limpio:
        return None
    qr = segno.make(limpio, error="m", micro=False)
    svg = qr.svg_inline(
        scale=ESCALA_SVG,
        border=MARGEN_MODULOS,
        dark="#000000",
        light="#ffffff",
        omitsize=False,
        svgclass="qr-svg",
    )
    return svg if isinstance(svg, str) and svg.lstrip().startswith("<svg") else None


_generador: GeneradorSvg = generar_svg_segno


def usar_generador(generador: GeneradorSvg | None) -> None:
    """Fija el generador de SVG; None restablece el generador por defecto (`segno`)."""
    global _generador
    _generador = generar_svg_segno if generador is None else generador


def svg_del_codigo(codigo: str) -> str | None:
    """El SVG del QR, o None si el generador devuelve algo que no es un SVG válido."""
    svg = _generador(codigo)
    if not isinstance(svg, str) or not svg.lstrip().startswith("<svg"):
        return None
    return svg
