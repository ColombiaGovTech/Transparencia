"""Retira documento, teléfono y clave del texto antes de que llegue a un modelo (issue #23, CA-12).

Regla 5 de TRAZA: ningún modelo recibe documento, nombre ni teléfono. El nombre no se puede
retirar sin perder la extracción (el comerciante lo dice para que se capture) y el ADR 0011 lo
admite tras el aviso previo; documento, teléfono y clave sí se retiran siempre. El servidor los
pide en campos propios y los valida con reglas.

Se retira por forma, no por contexto: toda secuencia de seis o más cifras (con puntos, espacios
o guiones entre grupos) sale del texto, porque así se escriben una cédula, un celular y una
clave de seis dígitos. Una dirección ("Calle 5 # 34-12") conserva sus números cortos.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

RETIRADO = "[dato retirado]"

# Celular colombiano: 3XX XXX XXXX, con o sin +57, paréntesis y separadores.
_CELULAR = re.compile(r"(?<!\d)(?:\+?57[\s.-]?)?\(?3\d{2}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
# Clave anunciada: "clave", "contraseña" o "pin" seguidos de cuatro a ocho cifras.
_CLAVE = re.compile(r"(?i)\b(clave|contrase[ñn]a|pin)\b\s*(?:es|:|=|de)?\s*(\d[\d\s.-]{2,10}\d)")
# Cualquier otra secuencia de seis o más cifras, aunque se dicte en pares o cifra por cifra
# ("10 23 45 67 89", "4 8 2 9 1 3") o lleve puntos, apóstrofo, guiones o paréntesis.
_LARGA = re.compile(r"(?<!\d)\d(?:[\s.'\-()]{0,2}\d){5,}(?!\d)")
# Palabras con que alguien anuncia su documento o su clave: solo entonces se le explica por qué
# no se toman del mensaje. Un monto ("perdí 5.000.000") también se retira, sin regaño.
_ANUNCIO = re.compile(r"(?i)\b(c[eé]dula|documento|cc|ce|ti|pasaporte|ppt|clave|contrase[ñn]a|pin)\b")


@dataclass(frozen=True)
class TextoFiltrado:
    texto: str
    retirados: tuple[str, ...] = field(default_factory=tuple)  # qué clases de dato se retiraron
    telefono: str | None = None  # el celular hallado, para proponerlo en el resumen (no va al modelo)
    anunciado: bool = False  # la persona nombró su documento o su clave en el mensaje


def _cifras(valor: str) -> str:
    return re.sub(r"\D", "", valor)


def retirar_sensibles(texto: str) -> TextoFiltrado:
    """Devuelve el texto sin documento, teléfono ni clave, y qué se retiró."""
    retirados: list[str] = []
    telefono: str | None = None
    limpio = texto or ""

    def _clave(m: re.Match[str]) -> str:
        retirados.append("clave")
        return f"{m.group(1)} {RETIRADO}"

    limpio = _CLAVE.sub(_clave, limpio)

    def _celular(m: re.Match[str]) -> str:
        nonlocal telefono
        retirados.append("telefono")
        cifras = _cifras(m.group(0))
        telefono = telefono or cifras[-10:]
        return RETIRADO

    limpio = _CELULAR.sub(_celular, limpio)

    def _larga(m: re.Match[str]) -> str:
        if len(_cifras(m.group(0))) < 6:
            return m.group(0)  # número corto: parte de una dirección o de una cantidad
        retirados.append("documento")
        return RETIRADO

    limpio = _LARGA.sub(_larga, limpio)
    anunciado = bool(_ANUNCIO.search(texto or "")) and ("documento" in retirados or "clave" in retirados)
    return TextoFiltrado(texto=limpio, retirados=tuple(dict.fromkeys(retirados)), telefono=telefono, anunciado=anunciado)


def contiene_sensibles(texto: str) -> bool:
    """True si el texto conserva una forma de documento, teléfono o clave (para las pruebas)."""
    return retirar_sensibles(texto).texto != (texto or "")
