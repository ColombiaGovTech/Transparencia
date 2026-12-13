"""Forma de una celda: lo único del contenido que puede salir hacia el modelo."""

from __future__ import annotations

import re
import unicodedata

# --- CONSTANTS ------------------------------------------------------------

MAX_CARACTERES_FORMA = 12
MARCA_DE_RECORTE = "…"
PROPORCION_MINIMA_DE_DATOS = 0.5
_PATRON_SOLO_DIGITOS = re.compile(r"\d+")
_PATRON_TELEFONO = re.compile(r"\+?\d[\d\s\-().]{6,}")
_PATRON_FECHA = re.compile(r"\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}")


# --- HELPERS --------------------------------------------------------------

# Pasa a minúsculas y quita tildes y espacios, para comparar textos sin ruido.
def clave_de_comparacion(texto: str) -> str:
    sin_tildes = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", "", sin_tildes.lower())


# Dice si una celda tiene forma de dato (solo dígitos, teléfono o fecha) y no de encabezado.
def tiene_forma_de_dato(celda: str) -> bool:
    valor = str(celda or "").strip()
    if not valor:
        return False
    return bool(
        _PATRON_SOLO_DIGITOS.fullmatch(valor) or _PATRON_TELEFONO.fullmatch(valor) or _PATRON_FECHA.fullmatch(valor)
    )


# --- MAIN -----------------------------------------------------------------

# Cambia cada letra por A/a y cada dígito por 9, y recorta; nunca deja salir el valor real.
def forma_de_celda(celda: str) -> str:
    forma = []
    # 1. Keep only the shape: case for letters, 9 for digits, symbols as they are.
    for caracter in str(celda or "").strip():
        if caracter.isdigit():
            forma.append("9")
        elif caracter.isalpha():
            forma.append("A" if caracter.isupper() else "a")
        else:
            forma.append(caracter if caracter.isprintable() else "?")
    # 2. Trim long shapes so even the length of a long free text stays vague.
    texto = "".join(forma)
    if len(texto) > MAX_CARACTERES_FORMA:
        return texto[:MAX_CARACTERES_FORMA] + MARCA_DE_RECORTE
    return texto


# Decide si la primera fila es un encabezado: lo es si menos de la mitad de sus celdas parecen datos.
def parece_encabezado(primera_fila: list[str]) -> bool:
    celdas_con_texto = [celda for celda in primera_fila if str(celda or "").strip()]
    if not celdas_con_texto:
        return False
    # 1. Count cells that look like data (digits, phones, dates); headers are words.
    con_forma_de_dato = sum(1 for celda in celdas_con_texto if tiene_forma_de_dato(celda))
    # 2. More than half data-like means the first row is a record, so we must not guess.
    return con_forma_de_dato / len(celdas_con_texto) <= PROPORCION_MINIMA_DE_DATOS
