"""Forma de una celda: lo único del contenido que puede salir hacia el modelo."""

from __future__ import annotations

import re
import unicodedata

# --- CONSTANTS ------------------------------------------------------------

MAX_CARACTERES_FORMA = 12
MARCA_DE_RECORTE = "…"
PROPORCION_MINIMA_DE_DATOS = 0.5
MARCA_DIGITO = "9"
MIN_DIGITOS_TELEFONO = 7
ANCHO_FECHA = (1, 4)
ANCHO_DIA_MES = (1, 2)
INDICE_PRIMER_ELEMENTO = 0
INDICE_SEGUNDO_ELEMENTO = 1
_PATRON_SOLO_DIGITOS = re.compile(r"\d+")
_PATRON_TELEFONO = re.compile(rf"\+?\d[\d\s\-().]{{{MIN_DIGITOS_TELEFONO - 1},}}")
_PATRON_FECHA = re.compile(
    rf"\d{{{ANCHO_FECHA[INDICE_PRIMER_ELEMENTO]},{ANCHO_FECHA[INDICE_SEGUNDO_ELEMENTO]}}}[/.-]"
    rf"\d{{{ANCHO_DIA_MES[INDICE_PRIMER_ELEMENTO]},{ANCHO_DIA_MES[INDICE_SEGUNDO_ELEMENTO]}}}[/.-]"
    rf"\d{{{ANCHO_FECHA[INDICE_PRIMER_ELEMENTO]},{ANCHO_FECHA[INDICE_SEGUNDO_ELEMENTO]}}}"
)


# --- HELPERS --------------------------------------------------------------

# Removes accents and spaces and lowercases text for consistent comparisons.
def clave_de_comparacion(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", "", sin_tildes.lower())


# Checks whether a cell looks like data rather than a header.
def tiene_forma_de_dato(celda: str) -> bool:
    valor = str(celda or "").strip()
    if not valor:
        return False
    return bool(
        _PATRON_SOLO_DIGITOS.fullmatch(valor) or _PATRON_TELEFONO.fullmatch(valor) or _PATRON_FECHA.fullmatch(valor)
    )


# --- MAIN -----------------------------------------------------------------

# Replaces letters and digits with shape markers and truncates without exposing values.
def forma_de_celda(celda: str) -> str:
    forma = []
    # 1. Keep only the shape: case for letters, 9 for digits, symbols as they are.
    for caracter in str(celda or "").strip():
        if caracter.isdigit():
            forma.append(MARCA_DIGITO)
        elif caracter.isalpha():
            forma.append("A" if caracter.isupper() else "a")
        else:
            forma.append(caracter if caracter.isprintable() else "?")
    # 2. Trim long shapes so even the length of a long free text stays vague.
    texto = "".join(forma)
    if len(texto) > MAX_CARACTERES_FORMA:
        return texto[:MAX_CARACTERES_FORMA] + MARCA_DE_RECORTE
    return texto


# Identifies a header when at most half of its non-empty cells look like data.
def parece_encabezado(primera_fila: list[str]) -> bool:
    celdas_con_texto = [celda for celda in primera_fila if str(celda or "").strip()]
    if not celdas_con_texto:
        return False
    # 1. Count cells that look like data (digits, phones, dates); headers are words.
    con_forma_de_dato = sum(1 for celda in celdas_con_texto if tiene_forma_de_dato(celda))
    # 2. More than half data-like means the first row is a record, so we must not guess.
    return con_forma_de_dato / len(celdas_con_texto) <= PROPORCION_MINIMA_DE_DATOS
