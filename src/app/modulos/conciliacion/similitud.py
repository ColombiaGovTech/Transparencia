"""Normalización y similitud de textos para la conciliación, en el servidor y sin modelo.

La similitud es la de `fuzz.token_sort_ratio` de rapidfuzz que fija el ADR 0006: similitud
Indel (200 · LCS / (largo1 + largo2)) entre los tokens ordenados, reescalada a 0..1. Se
implementa aquí con la biblioteca estándar mientras rapidfuzz no esté en `requirements.txt`;
`test_conciliacion_similitud.py` fija sus valores para que el cambio de una a otra sea exacto.
"""

from __future__ import annotations

import re
import unicodedata

# --- CONSTANTS ------------------------------------------------------------

SIMILITUD_MAXIMA = 1.0
SIMILITUD_MINIMA = 0.0
_PATRON_NO_ALFANUMERICO = re.compile(r"[^a-z0-9]+")
# Colombian address abbreviations, expanded so "Cl 5 Cra 10" and "Calle 5 Carrera 10" compare equal.
ABREVIATURAS_DE_DIRECCION: dict[str, str] = {
    "cl": "calle",
    "cll": "calle",
    "calle": "calle",
    "cra": "carrera",
    "cr": "carrera",
    "kr": "carrera",
    "kra": "carrera",
    "carrera": "carrera",
    "av": "avenida",
    "avda": "avenida",
    "avenida": "avenida",
    "ak": "avenida carrera",
    "ac": "avenida calle",
    "dg": "diagonal",
    "diag": "diagonal",
    "diagonal": "diagonal",
    "tv": "transversal",
    "tr": "transversal",
    "trans": "transversal",
    "transv": "transversal",
    "transversal": "transversal",
    "no": "numero",
    "nro": "numero",
    "num": "numero",
    "numero": "numero",
    "n": "numero",
    "bis": "bis",
    "sur": "sur",
    "este": "este",
}


# --- HELPERS --------------------------------------------------------------

# Length of the longest common subsequence, the core of the Indel similarity.
def _lcs(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    anterior = [0] * (len(b) + 1)
    for caracter_a in a:
        actual = [0]
        for posicion, caracter_b in enumerate(b, start=1):
            actual.append(anterior[posicion - 1] + 1 if caracter_a == caracter_b else max(anterior[posicion], actual[-1]))
        anterior = actual
    return anterior[-1]


# --- MAIN -----------------------------------------------------------------

# Lowercase, no accents, no punctuation, single spaces: "Panadería  La 5ta" -> "panaderia la 5ta".
def normalizar_texto(texto: str | None) -> str:
    sin_tildes = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return _PATRON_NO_ALFANUMERICO.sub(" ", sin_tildes.lower()).strip()


# Normalizes an address and expands street-type abbreviations token by token.
def normalizar_direccion(texto: str | None) -> str:
    # 1. "#" means "número" in Colombian addresses; keep it as a word before punctuation is removed.
    con_numero = str(texto or "").replace("#", " numero ").replace("N°", " numero ").replace("Nº", " numero ")
    tokens = normalizar_texto(con_numero).split()
    return " ".join(ABREVIATURAS_DE_DIRECCION.get(token, token) for token in tokens)


# Indel similarity of two strings, 0..1 (rapidfuzz `fuzz.ratio` / 100).
def similitud_indel(a: str, b: str) -> float:
    if not a and not b:
        return SIMILITUD_MAXIMA
    return 2 * _lcs(a, b) / (len(a) + len(b))


# Token-sort similarity, 0..1 (rapidfuzz `fuzz.token_sort_ratio` / 100), on already normalized text.
def similitud_token_sort(a: str, b: str) -> float:
    return similitud_indel(" ".join(sorted(a.split())), " ".join(sorted(b.split())))
