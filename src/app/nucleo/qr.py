"""Identificador del QR del beneficiario (issue #24): opaco, sin datos personales y revocable.

El QR contiene solo un código de 128 bits de un generador criptográfico, en base32 sin
relleno (26 caracteres, A-Z y 2-7). La base nunca lo guarda en claro:

- `codigo_hmac`: HMAC-SHA256 del código con la llave `indice_ciego` y una etiqueta propia,
  para resolverlo sin descifrar. Lleva la versión de la llave.
- `codigo_cifrado`: el código cifrado y atado a su fila, para que el comerciante vuelva a
  ver su QR.

La tabla `identificador_qr` es del módulo registro (#24); este archivo da las piezas que
no dependen de ningún módulo. Resolver un código se hace con `Sesion.resolver_qr`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from uuid import UUID

from . import configuracion, seudonimo

LARGO = 26
_FORMA = re.compile(r"[A-Z2-7]{26}")
_ETIQUETA = b"traza/qr"
TABLA, CAMPO_CIFRADO = "identificador_qr", "codigo_cifrado"


def nuevo_codigo() -> str:
    """128 bits aleatorios en base32 sin relleno: 26 caracteres sin ningún significado."""
    return base64.b32encode(secrets.token_bytes(16)).decode("ascii").rstrip("=")


def normalizar(codigo: str | None) -> str | None:
    """El código en su forma canónica, o None si no tiene la forma de un código de TRAZA."""
    texto = (codigo or "").strip().upper()
    return texto if _FORMA.fullmatch(texto) else None


def _hmac(codigo: str, llave: bytes) -> bytes:
    return hmac.new(llave, _ETIQUETA + b"\x1f" + codigo.encode("ascii"), hashlib.sha256).digest()


def huella(codigo: str) -> tuple[bytes, int]:
    """HMAC del código con la versión activa de la llave, para guardarlo."""
    canonico = normalizar(codigo)
    if canonico is None:
        raise ValueError("El código del QR no tiene la forma esperada.")
    version, llaves = configuracion.llaves("indice_ciego")
    return _hmac(canonico, llaves[version]), version


def huellas_candidatas(codigo: str) -> list[bytes]:
    """Una huella por cada versión de llave configurada, para resolver. [] si la forma no sirve."""
    canonico = normalizar(codigo)
    if canonico is None:
        return []
    _, llaves = configuracion.llaves("indice_ciego")
    return [_hmac(canonico, llave) for _, llave in sorted(llaves.items(), reverse=True)]


def cifrar_codigo(codigo: str, id_fila: UUID | str) -> bytes:
    """El código cifrado y atado a su fila de `identificador_qr`."""
    canonico = normalizar(codigo)
    if canonico is None:
        raise ValueError("El código del QR no tiene la forma esperada.")
    return seudonimo.cifrar_campo(canonico, tabla=TABLA, campo=CAMPO_CIFRADO, id_fila=id_fila)


def descifrar_codigo(blob: bytes, id_fila: UUID | str) -> str:
    return seudonimo.descifrar_campo(blob, tabla=TABLA, campo=CAMPO_CIFRADO, id_fila=id_fila).decode("ascii")
