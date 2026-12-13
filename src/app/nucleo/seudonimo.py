"""Seudónimo del documento y cifrado por campo.

- Seudónimo: HMAC-SHA256 sobre el tipo y el número del documento ya normalizados,
  con una llave versionada que vive en la configuración (nunca en la base). La
  versión de la llave se guarda en cada fila para poder rotarla.
- Cifrado: AES-256-GCM por campo, con datos asociados (tabla, campo, id) que atan
  el texto cifrado a su fila: copiarlo a otra fila o a otro campo falla al
  descifrar.

El documento de identidad nunca se guarda en claro. Un hash simple no sirve:
hay pocos números de documento posibles y se revierten por enumeración.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import struct
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import configuracion

FORMATO_CIFRADO = 1
_NONCE = 12
_ENCABEZADO = struct.Struct(">BH")  # formato, versión de llave
_SEPARADOR = b"\x1f"
_ETIQUETA_DOCUMENTO = b"traza/documento"
_ETIQUETA_CAMPO = b"traza/campo"
_ETIQUETA_CIEGO = b"traza/indice-ciego"
TIPOS_CIEGOS = ("telefono", "correo")


class DocumentoInvalido(ValueError):
    pass


class CifradoInvalido(ValueError):
    """El texto cifrado no corresponde a esa fila y campo, o fue alterado."""


# ------------------------------------------------------------- normalización

def normalizar_tipo(tipo: str) -> str:
    valor = re.sub(r"[^A-Za-z]", "", tipo or "").upper()
    if not 2 <= len(valor) <= 4:
        raise DocumentoInvalido("El tipo de documento debe tener de 2 a 4 letras (CC, CE, TI, PA, PPT...).")
    return valor


def normalizar_numero(numero: str) -> str:
    """Quita separadores y espacios y pasa a mayúsculas. Los numéricos pierden ceros a la izquierda."""
    valor = re.sub(r"[\s.\-,_/]", "", str(numero or "")).upper()
    if not re.fullmatch(r"[A-Z0-9]{3,20}", valor):
        raise DocumentoInvalido("El número de documento debe tener de 3 a 20 letras o dígitos.")
    if valor.isdigit():
        valor = valor.lstrip("0")
        if len(valor) < 3:
            raise DocumentoInvalido("El número de documento debe tener de 3 a 20 letras o dígitos.")
    return valor


# ------------------------------------------------------------------ seudónimo

def _mensaje_documento(tipo: str, numero: str) -> bytes:
    return _SEPARADOR.join(
        (_ETIQUETA_DOCUMENTO, normalizar_tipo(tipo).encode(), normalizar_numero(numero).encode())
    )


def seudonimo_documento(tipo: str, numero: str, *, version: int | None = None) -> tuple[bytes, int]:
    """Devuelve (seudónimo de 32 bytes, versión de la llave usada)."""
    activa, todas = configuracion.llaves("seudonimo")
    usada = activa if version is None else version
    if usada not in todas:
        raise configuracion.ConfigInvalida([f"seguridad.seudonimo.llaves.{usada}"], [])
    return hmac.new(todas[usada], _mensaje_documento(tipo, numero), hashlib.sha256).digest(), usada


def seudonimos_candidatos(tipo: str, numero: str) -> list[tuple[bytes, int]]:
    """El seudónimo con cada versión de llave configurada, para buscar tras una rotación."""
    _, todas = configuracion.llaves("seudonimo")
    return [seudonimo_documento(tipo, numero, version=v) for v in sorted(todas)]


# --------------------------------------------------------------- índice ciego
# Permite buscar un teléfono o un correo sin guardarlo en claro: HMAC-SHA256 del
# valor normalizado con la llave `indice_ciego`, distinta de la del documento.

class ContactoInvalido(ValueError):
    pass


def normalizar_telefono(telefono: str) -> str:
    """Solo dígitos; un número colombiano con indicativo 57 pierde el indicativo."""
    digitos = re.sub(r"[^0-9]", "", str(telefono or ""))
    if len(digitos) == 12 and digitos.startswith("57"):
        digitos = digitos[2:]
    if not 7 <= len(digitos) <= 15:
        raise ContactoInvalido("El teléfono debe tener de 7 a 15 dígitos.")
    return digitos


def normalizar_correo(correo: str) -> str:
    valor = str(correo or "").strip().lower()
    if len(valor) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", valor):
        raise ContactoInvalido("El correo no tiene una forma válida.")
    return valor


def _normalizar_ciego(tipo: str, valor: str) -> str:
    if tipo == "telefono":
        return normalizar_telefono(valor)
    if tipo == "correo":
        return normalizar_correo(valor)
    raise ContactoInvalido(f"Tipo de índice ciego desconocido: {tipo!r}.")


def indice_ciego(tipo: str, valor: str, *, version: int | None = None) -> tuple[bytes, int]:
    """Devuelve (índice de 32 bytes, versión de la llave usada) del teléfono o el correo."""
    activa, todas = configuracion.llaves("indice_ciego")
    usada = activa if version is None else version
    if usada not in todas:
        raise configuracion.ConfigInvalida([f"seguridad.indice_ciego.llaves.{usada}"], [])
    mensaje = _SEPARADOR.join((_ETIQUETA_CIEGO, tipo.encode(), _normalizar_ciego(tipo, valor).encode()))
    return hmac.new(todas[usada], mensaje, hashlib.sha256).digest(), usada


def indices_ciegos_candidatos(tipo: str, valor: str) -> list[tuple[bytes, int]]:
    """El índice con cada versión de llave configurada, para buscar tras una rotación."""
    _, todas = configuracion.llaves("indice_ciego")
    return [indice_ciego(tipo, valor, version=v) for v in sorted(todas)]


# -------------------------------------------------------------------- cifrado

def _datos_asociados(tabla: str, campo: str, id_fila: UUID | str) -> bytes:
    return _SEPARADOR.join((_ETIQUETA_CAMPO, tabla.encode(), campo.encode(), str(id_fila).encode()))


def cifrar_campo(valor: bytes | str, *, tabla: str, campo: str, id_fila: UUID | str) -> bytes:
    """Cifra un campo atado a (tabla, campo, id). El id se genera antes de insertar la fila."""
    activa, todas = configuracion.llaves("cifrado")
    nonce = os.urandom(_NONCE)
    claro = valor.encode("utf-8") if isinstance(valor, str) else valor
    cifrado = AESGCM(todas[activa]).encrypt(nonce, claro, _datos_asociados(tabla, campo, id_fila))
    return _ENCABEZADO.pack(FORMATO_CIFRADO, activa) + nonce + cifrado


def descifrar_campo(blob: bytes, *, tabla: str, campo: str, id_fila: UUID | str) -> bytes:
    """Descifra con la llave de la versión que lleva el propio texto cifrado."""
    blob = bytes(blob)
    if len(blob) < _ENCABEZADO.size + _NONCE + 16:
        raise CifradoInvalido("Texto cifrado demasiado corto.")
    formato, version = _ENCABEZADO.unpack_from(blob)
    if formato != FORMATO_CIFRADO:
        raise CifradoInvalido(f"Formato de cifrado desconocido: {formato}.")
    _, todas = configuracion.llaves("cifrado")
    if version not in todas:
        raise CifradoInvalido(f"No hay llave de cifrado para la versión {version}.")
    inicio = _ENCABEZADO.size
    nonce, cuerpo = blob[inicio : inicio + _NONCE], blob[inicio + _NONCE :]
    try:
        return AESGCM(todas[version]).decrypt(nonce, cuerpo, _datos_asociados(tabla, campo, id_fila))
    except InvalidTag as exc:
        raise CifradoInvalido("El texto cifrado no corresponde a esa fila y campo.") from exc
