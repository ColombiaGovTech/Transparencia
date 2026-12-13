"""Catálogo único de los tipos de apoyo de TRAZA.

Es la fuente de los valores canónicos de `programa.tipo_apoyo` y `registro_ayuda.tipo_apoyo`:
los de `datos_simulados/programas.json` y los del glosario (`docs/producto/glosario.md`). Quien
reciba un tipo de apoyo escrito por una persona, un archivo o un chat lo pasa por
`normalizar_tipo_apoyo` y guarda el valor canónico, o nada si no empareja.

El emparejamiento es exacto sobre el texto normalizado (minúsculas, sin tildes, espacios
simples). No hay emparejamiento aproximado: lo que no está en la lista de sinónimos no se
adivina, porque confundir un tipo de apoyo cambia el puntaje de recepción previa (ADR 0007).
"""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping

# Valor canónico -> sinónimos. El valor canónico también cuenta como sinónimo de sí mismo.
# Los sinónimos se escriben como los diría una persona; se normalizan al armar el índice.
_SINONIMOS_POR_TIPO: Mapping[str, tuple[str, ...]] = {
    "kit de recuperación": (
        "kit de recuperacion",
        "kit recuperacion",
        "kits de recuperacion",
        # La ingesta ya lo lee así (`ingesta/_archivos.py`); se conserva para que adoptar el
        # catálogo no cambie lo que hoy importa.
        "kit de herramientas",
    ),
    "kit de alimentos": (
        "kit alimentos",
        "kits de alimentos",
        "kit alimenticio",
        "kit de mercado",
        "mercado",
        "mercado solidario",
        "alimentos",  # el glosario lo llama "alimentos"; es el mismo tipo
        "ayuda alimentaria",
    ),
    "bono de arriendo": (
        "bono arriendo",
        "bonos de arriendo",
        "bono para arriendo",
        "arriendo",
        "apoyo de arriendo",
    ),
    "herramientas": (
        "herramienta",
    ),
    "dinero": (
        "efectivo",
        "apoyo en dinero",
        "apoyo economico",
        "transferencia monetaria",
        "subsidio en dinero",
    ),
}

# Valores canónicos, en el orden en que se muestran.
TIPOS_DE_APOYO: tuple[str, ...] = tuple(_SINONIMOS_POR_TIPO)


def _clave(texto: str) -> str:
    """Minúsculas, sin tildes y con los espacios reducidos a uno; vacío si no queda nada."""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sin_tildes.lower().split())


def _indice() -> dict[str, str]:
    """Texto normalizado -> valor canónico. Un sinónimo en dos tipos es un error de este archivo."""
    indice: dict[str, str] = {}
    for tipo, sinonimos in _SINONIMOS_POR_TIPO.items():
        for texto in (tipo, *sinonimos):
            clave = _clave(texto)
            previo = indice.setdefault(clave, tipo)
            if previo != tipo:
                raise ValueError(f"El sinónimo {texto!r} está en {previo!r} y en {tipo!r}.")
    return indice


_TIPO_POR_CLAVE: dict[str, str] = _indice()


def sinonimos_de(tipo: str) -> tuple[str, ...]:
    """Los textos normalizados que emparejan con un valor canónico, él mismo incluido."""
    if tipo not in _SINONIMOS_POR_TIPO:
        raise KeyError(tipo)
    return tuple(clave for clave, valor in _TIPO_POR_CLAVE.items() if valor == tipo)


def normalizar_tipo_apoyo(texto: str | None) -> str | None:
    """El valor canónico del tipo de apoyo que `texto` nombra, o None si no empareja con ninguno.

    Ignora mayúsculas, tildes y espacios de más. Nunca inventa: un texto vacío, desconocido o
    que solo se parece a un tipo devuelve None, y la persona o el flujo que llama decide qué
    hacer (preguntar, dejar sin clasificar).
    """
    if not isinstance(texto, str):
        return None
    clave = _clave(texto)
    return _TIPO_POR_CLAVE.get(clave) if clave else None
