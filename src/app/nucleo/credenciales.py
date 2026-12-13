"""Claves de acceso: reglas, hash y verificación.

- Comerciante: clave numérica de seis dígitos, sin dígitos iguales ni seguidos.
- Usuario de organización y entregador: contraseña de al menos 12 caracteres.

El hash es scrypt (biblioteca estándar de Python, sin dependencias nuevas), con sal
aleatoria y costo configurable (`seguridad.acceso.scrypt_n`, por defecto 2^17,
r=8, p=1, el mínimo que recomienda OWASP). Antes de scrypt la clave pasa por un
HMAC con la llave de sesión ("pimienta"): una clave de seis dígitos tiene solo un
millón de valores, y sin la llave, que no vive en la base, una copia robada de la
tabla no sirve para recorrerlos.

Formato guardado: `scrypt$v1$<version_llave>$<n>$<r>$<p>$<sal>$<hash>` en base64.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from functools import lru_cache

from . import configuracion

_PREFIJO = "scrypt$v1"
_ETIQUETA = b"traza/clave"
_R, _P, _LARGO_SAL, _LARGO_HASH = 8, 1, 16, 32
LARGO_MINIMO_CONTRASENA = 12
LARGO_MAXIMO_CONTRASENA = 256


class ClaveInvalida(ValueError):
    """La clave no cumple la regla de su tipo de cuenta. El mensaje se puede mostrar."""


# ------------------------------------------------------------------- reglas

def validar_clave_comerciante(clave: str) -> str:
    """Seis dígitos, ni todos iguales ni seguidos (123456, 654321). CL-9."""
    clave = str(clave or "")
    if not re.fullmatch(r"[0-9]{6}", clave):
        raise ClaveInvalida("La clave debe tener exactamente seis dígitos.")
    digitos = [int(d) for d in clave]
    pasos = {b - a for a, b in zip(digitos, digitos[1:])}
    if pasos == {0}:
        raise ClaveInvalida("La clave no puede tener los seis dígitos iguales.")
    if pasos in ({1}, {-1}):
        raise ClaveInvalida("La clave no puede ser una serie de dígitos seguidos.")
    return clave


def validar_contrasena(contrasena: str) -> str:
    contrasena = str(contrasena or "")
    if len(contrasena) < LARGO_MINIMO_CONTRASENA:
        raise ClaveInvalida(f"La contraseña debe tener al menos {LARGO_MINIMO_CONTRASENA} caracteres.")
    if len(contrasena) > LARGO_MAXIMO_CONTRASENA:
        raise ClaveInvalida(f"La contraseña admite hasta {LARGO_MAXIMO_CONTRASENA} caracteres.")
    return contrasena


def validar_para_tipo(tipo: str, clave: str) -> str:
    """`telefono` es la cuenta del comerciante; `correo`, la de organización y entregador."""
    if tipo == "telefono":
        return validar_clave_comerciante(clave)
    if tipo == "correo":
        return validar_contrasena(clave)
    raise ClaveInvalida(f"Tipo de cuenta desconocido: {tipo!r}.")


# ------------------------------------------------------------- hash y verificación

def _b64(datos: bytes) -> str:
    return base64.b64encode(datos).decode("ascii")


def _con_pimienta(clave: str, version: int) -> bytes:
    _, llaves = configuracion.llaves("sesion")
    if version not in llaves:
        raise configuracion.ConfigInvalida([f"seguridad.sesion.llaves.{version}"], [])
    return hmac.new(llaves[version], _ETIQUETA + b"\x1f" + clave.encode("utf-8"), hashlib.sha256).digest()


def _scrypt(material: bytes, sal: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(material, salt=sal, n=n, r=r, p=p, maxmem=256 * 1024 * 1024, dklen=_LARGO_HASH)


def hash_clave(clave: str) -> str:
    """Hash para guardar. La clave ya debe estar validada para su tipo de cuenta."""
    version, _ = configuracion.llaves("sesion")
    n = configuracion.acceso()["scrypt_n"]
    sal = os.urandom(_LARGO_SAL)
    derivada = _scrypt(_con_pimienta(clave, version), sal, n, _R, _P)
    return "$".join((_PREFIJO, str(version), str(n), str(_R), str(_P), _b64(sal), _b64(derivada)))


def verificar_clave(clave: str, guardado: str) -> bool:
    """Compara en tiempo constante. Un hash ilegible o de otra llave es un no, nunca un error."""
    try:
        prefijo, formato, version, n, r, p, sal, esperado = guardado.split("$")
        if f"{prefijo}${formato}" != _PREFIJO:
            return False
        derivada = _scrypt(
            _con_pimienta(str(clave or ""), int(version)), base64.b64decode(sal), int(n), int(r), int(p)
        )
        return hmac.compare_digest(derivada, base64.b64decode(esperado))
    except (ValueError, TypeError, configuracion.ConfigInvalida):
        return False


@lru_cache(maxsize=4)
def _hash_senuelo(_version: int, _n: int) -> str:
    return hash_clave("señuelo-sin-cuenta")


def gastar_tiempo_como_si_verificara(clave: str) -> None:
    """Para una cuenta inexistente: el mismo trabajo que una verificación real.

    Así el tiempo de respuesta no delata si la cuenta existe (CA-21).
    """
    version, _ = configuracion.llaves("sesion")
    verificar_clave(clave, _hash_senuelo(version, configuracion.acceso()["scrypt_n"]))
