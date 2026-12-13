"""Controles de seguridad para el formulario web sin JavaScript (issue [05] #13).

- Token CSRF firmado con HMAC-SHA256 (sin estado en servidor).
- Sellado HMAC del hash de clave durante la pantalla de resumen (la clave en claro
  nunca viaja en el HTML ni se guarda en memoria).
- Limitador de frecuencia por dirección IP (20 envíos por minuto, configurable,
  con cálculo de `Retry-After`).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import math
import os
import secrets
import threading
import time
from collections import deque

from ...nucleo import configuracion

_LLAVE_EFIMERA = os.urandom(32)
TTL_CSRF_SEGUNDOS = 7200
TTL_CLAVE_SELLADA_SEGUNDOS = 1800


def _llave_firma(proposito: bytes) -> bytes:
    try:
        activa, todas = configuracion.llaves("seudonimo")
        base = todas[activa]
    except Exception:  # noqa: BLE001 - respaldo para pruebas unitarias aisladas
        base = _LLAVE_EFIMERA
    return hmac.new(base, b"traza/registro/" + proposito, hashlib.sha256).digest()


def _firmar(proposito: bytes, carga: bytes) -> str:
    return hmac.new(_llave_firma(proposito), carga, hashlib.sha256).hexdigest()


# ------------------------------------------------------------------------- CSRF

def generar_token_csrf(*, ahora: float | None = None) -> str:
    """Genera un token CSRF firmado con sello de tiempo y nonce aleatorio."""
    ts = int(time.time() if ahora is None else ahora)
    nonce = secrets.token_hex(16)
    cuerpo = f"{ts:x}.{nonce}"
    firma = _firmar(b"csrf", cuerpo.encode("ascii"))
    return f"{cuerpo}.{firma}"


def validar_token_csrf(token: str | None, *, ahora: float | None = None, ttl: int = TTL_CSRF_SEGUNDOS) -> bool:
    """Valida firma y vigencia del token CSRF en tiempo constante (CL-10)."""
    if not token or not isinstance(token, str):
        return False
    partes = token.split(".")
    if len(partes) != 3:
        return False
    ts_hex, nonce, firma = partes
    try:
        ts = int(ts_hex, 16)
    except ValueError:
        return False
    if not nonce:
        return False
    esperada = _firmar(b"csrf", f"{ts_hex}.{nonce}".encode("ascii"))
    if not hmac.compare_digest(firma, esperada):
        return False
    actual = time.time() if ahora is None else ahora
    return -60 <= (actual - ts) <= ttl


# ----------------------------------------------------------- sellado de hash PIN

def sellar_clave_hash(clave_hash: str, clave_idempotencia: str, *, ahora: float | None = None) -> str:
    """Envuelve el hash scrypt de la clave atado a `clave_idempotencia` para la pantalla de resumen."""
    ts = int(time.time() if ahora is None else ahora)
    hash_b64 = base64.urlsafe_b64encode(clave_hash.encode("utf-8")).decode("ascii")
    cuerpo = f"{ts:x}.{hash_b64}"
    firma = _firmar(b"clave", f"{cuerpo}|{clave_idempotencia}".encode("utf-8"))
    return f"{cuerpo}.{firma}"


def abrir_clave_sellada(
    sello: str | None,
    clave_idempotencia: str,
    *,
    ahora: float | None = None,
    ttl: int = TTL_CLAVE_SELLADA_SEGUNDOS,
) -> str | None:
    """Verifica el sello de la clave; devuelve el hash scrypt si es válido y no expiró."""
    if not sello or not clave_idempotencia:
        return None
    partes = sello.split(".")
    if len(partes) != 3:
        return None
    ts_hex, hash_b64, firma = partes
    try:
        ts = int(ts_hex, 16)
    except ValueError:
        return None
    cuerpo = f"{ts_hex}.{hash_b64}"
    esperada = _firmar(b"clave", f"{cuerpo}|{clave_idempotencia}".encode("utf-8"))
    if not hmac.compare_digest(firma, esperada):
        return None
    actual = time.time() if ahora is None else ahora
    if not (-60 <= (actual - ts) <= ttl):
        return None
    try:
        clave_hash = base64.urlsafe_b64decode(hash_b64.encode("ascii")).decode("utf-8")
    except ValueError:
        return None
    return clave_hash if clave_hash.startswith("scrypt$") else None


def firmar_sesion_inicial(beneficiario_id: str, *, ahora: float | None = None) -> str:
    """Token opaco firmado de primera sesión tras confirmar el registro (CA-8)."""
    ts = int(time.time() if ahora is None else ahora)
    cuerpo = f"{beneficiario_id}.{ts:x}"
    firma = _firmar(b"sesion", cuerpo.encode("utf-8"))
    return f"{cuerpo}.{firma}"


# ----------------------------------------------------------- límite de frecuencia

class LimitadorFrecuencia:
    """Ventana deslizante por IP para limitar envíos del formulario (CA-16: 20/min)."""

    def __init__(self, limite: int = 20, ventana_segundos: int = 60) -> None:
        self.limite = limite
        self.ventana_segundos = ventana_segundos
        self._lock = threading.Lock()
        self._eventos: dict[str, deque[float]] = {}

    def verificar(self, origen: str, *, ahora: float | None = None) -> tuple[bool, int]:
        """Registra el intento si está permitido. Devuelve `(permitido, retry_after_segundos)`."""
        t = time.monotonic() if ahora is None else ahora
        clave = origen or "desconocido"
        with self._lock:
            cola = self._eventos.setdefault(clave, deque())
            corte = t - self.ventana_segundos
            while cola and cola[0] <= corte:
                cola.popleft()
            if len(cola) >= self.limite:
                espera = max(1, math.ceil((cola[0] + self.ventana_segundos) - t))
                return False, espera
            cola.append(t)
            return True, 0

    def limpiar(self) -> None:
        with self._lock:
            self._eventos.clear()
