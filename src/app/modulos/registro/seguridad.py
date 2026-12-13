"""Controles de seguridad del formulario web sin JavaScript (issue [05] #13; deuda en el issue #43).

- Token CSRF atado al navegador: el formulario deja una cookie propia (`__Host-traza-formulario`,
  HttpOnly, Secure, SameSite=Strict) con una llave aleatoria y el token que viaja en el HTML es el
  HMAC de esa llave. Quien copia un token de otro navegador no tiene su cookie, así que no sirve.
  Además se rechaza lo que el navegador marca como de otro origen (`Sec-Fetch-Site`, `Origin`).
- Memoria con vencimiento para lo que el servidor guarda entre pasos (borradores y resultados de
  confirmaciones): nada con datos personales vive más de su plazo ni crece sin tope.
- Limitador de frecuencia por dirección IP (20 envíos por minuto, configurable, con cálculo de
  `Retry-After`). La IP la entrega `nucleo.limite.ip_cliente`, nunca una cabecera del cliente.
"""

from __future__ import annotations

import hashlib
import hmac
import math
import os
import re
import secrets
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from typing import Generic, TypeVar
from urllib.parse import urlparse

from ...nucleo import configuracion

_LLAVE_EFIMERA = os.urandom(32)
COOKIE_FORMULARIO = "__Host-traza-formulario"
TTL_CSRF_SEGUNDOS = 7200
TTL_BORRADOR_SEGUNDOS = 1800
# Cinco minutos: alcanza para un doble envío o un reintento, y en un dispositivo compartido el QR de la
# persona anterior no queda disponible para quien llegue después.
TTL_CONFIRMACION_SEGUNDOS = 300
_PATRON_LLAVE = re.compile(r"[A-Za-z0-9_-]{32}")

T = TypeVar("T")


def _llave_firma(proposito: bytes) -> bytes:
    """Llave de firma del formulario para un propósito (hoy solo el CSRF).

    Sale de la versión activa del bloque `seguridad.seudonimo`, separada por la etiqueta
    `traza/registro/<propósito>` para que ese HMAC no se confunda con ningún otro uso de la llave. Rotar
    la versión activa solo invalida los formularios abiertos en ese momento (el token vale 2 horas).

    La llave efímera es solo para pruebas unitarias aisladas, sin `appsettings`. En un servidor real
    `configuracion.validar()` ya exigió estas llaves al arrancar, así que `ConfigInvalida` no ocurre; y
    cualquier otro error se propaga en lugar de firmar con una llave que nadie más conoce.
    """
    try:
        activa, todas = configuracion.llaves("seudonimo")
        base = todas[activa]
    except configuracion.ConfigInvalida:
        base = _LLAVE_EFIMERA
    return hmac.new(base, b"traza/registro/" + proposito, hashlib.sha256).digest()


def _firmar(proposito: bytes, carga: bytes) -> str:
    return hmac.new(_llave_firma(proposito), carga, hashlib.sha256).hexdigest()


# ------------------------------------------------------------------------- CSRF atado al navegador

def nueva_llave_de_formulario() -> str:
    """Llave aleatoria de un navegador, para su cookie. 32 caracteres de base64 seguro para URL."""
    return secrets.token_urlsafe(24)


def es_llave_de_formulario(valor: str | None) -> bool:
    """La cookie trae una llave con la forma que se emitió; cualquier otra cosa es no tenerla."""
    return isinstance(valor, str) and _PATRON_LLAVE.fullmatch(valor) is not None


def huella_de_llave(llave: str) -> str:
    """Identifica al navegador sin repetir su llave: ata los borradores y las confirmaciones a él."""
    return hashlib.sha256(b"traza/registro/huella\x1f" + llave.encode("ascii")).hexdigest()[:32]


def generar_token_csrf(llave: str, *, ahora: float | None = None) -> str:
    """Token CSRF: sello de tiempo y HMAC de la llave del navegador. Sin estado en el servidor."""
    ts = int(time.time() if ahora is None else ahora)
    firma = _firmar(b"csrf", f"{ts:x}|{llave}".encode("ascii"))
    return f"{ts:x}.{firma}"


def validar_token_csrf(
    token: str | None, llave: str | None, *, ahora: float | None = None, ttl: int = TTL_CSRF_SEGUNDOS
) -> bool:
    """Valida el token contra la llave de la cookie del mismo navegador, en tiempo constante (CL-10)."""
    if not token or not isinstance(token, str) or llave is None or not es_llave_de_formulario(llave):
        return False
    partes = token.split(".")
    if len(partes) != 2:
        return False
    ts_hex, firma = partes
    try:
        ts = int(ts_hex, 16)
    except ValueError:
        return False
    esperada = _firmar(b"csrf", f"{ts_hex}|{llave}".encode("ascii"))
    if not hmac.compare_digest(firma, esperada):
        return False
    actual = time.time() if ahora is None else ahora
    return -60 <= (actual - ts) <= ttl


def origen_permitido(*, origen: str | None, host: str | None, sec_fetch_site: str | None) -> bool:
    """Un envío legítimo sale de esta misma página: el formulario lo sirve la API y a ella vuelve.

    `Sec-Fetch-Site` (si el navegador lo manda) debe decir mismo origen o ninguno (alguien que escribió
    la dirección). `Origin` (si llega) debe ser el propio host: `null` y cualquier otro se rechazan.
    Sin ninguna de las dos cabeceras se acepta y manda la cookie.
    """
    if sec_fetch_site is not None and sec_fetch_site not in ("same-origin", "none"):
        return False
    if origen is None:
        return True
    return bool(host) and urlparse(origen).netloc == host


# ------------------------------------------------------------------ memoria con vencimiento

class MemoriaConVencimiento(Generic[T]):
    """Diccionario seguro entre hilos cuyas entradas vencen y que nunca pasa de un tope.

    Para lo que guarda el servidor entre dos pasos del formulario y puede llevar datos personales:
    vence a su plazo, se descarta lo vencido antes de crecer y, si aun así se llena, sale lo más viejo.
    Todo vive en la memoria del proceso (el MVP corre uno solo): nada se escribe a disco.
    """

    def __init__(
        self, ttl_segundos: float, *, maximo: int = 5000, reloj: Callable[[], float] = time.monotonic
    ) -> None:
        self.ttl_segundos = ttl_segundos
        self.maximo = maximo
        self._reloj = reloj
        self._lock = threading.Lock()
        self._entradas: OrderedDict[str, tuple[float, T]] = OrderedDict()

    def _descartar_vencidas(self, ahora: float) -> None:
        # El plazo es el mismo para todas: la más vieja es la primera en vencer.
        while self._entradas:
            clave = next(iter(self._entradas))
            if self._entradas[clave][0] > ahora:
                break
            del self._entradas[clave]

    def guardar(self, clave: str, valor: T) -> None:
        ahora = self._reloj()
        with self._lock:
            self._descartar_vencidas(ahora)
            self._entradas.pop(clave, None)
            while len(self._entradas) >= self.maximo:
                self._entradas.popitem(last=False)
            self._entradas[clave] = (ahora + self.ttl_segundos, valor)

    def obtener(self, clave: str) -> T | None:
        ahora = self._reloj()
        with self._lock:
            self._descartar_vencidas(ahora)
            entrada = self._entradas.get(clave)
            return None if entrada is None else entrada[1]

    def quitar(self, clave: str) -> T | None:
        with self._lock:
            entrada = self._entradas.pop(clave, None)
        return None if entrada is None else entrada[1]

    def limpiar(self) -> None:
        with self._lock:
            self._entradas.clear()

    def __len__(self) -> int:
        with self._lock:
            self._descartar_vencidas(self._reloj())
            return len(self._entradas)


# ----------------------------------------------------------- límite de frecuencia

class LimitadorFrecuencia:
    """Ventana deslizante por IP para limitar envíos del formulario (CA-16: 20/min)."""

    def __init__(self, limite: int = 20, ventana_segundos: int = 60) -> None:
        self.limite = limite
        self.ventana_segundos = ventana_segundos
        self._lock = threading.Lock()
        self._eventos: dict[str, deque[float]] = {}
        self._ultima_limpieza = 0.0

    def _limpiar_inactivas(self, t: float) -> None:
        """Quita las IP sin envíos recientes, para que el diccionario no crezca con cada visitante."""
        if t - self._ultima_limpieza < self.ventana_segundos:
            return
        self._ultima_limpieza = t
        corte = t - self.ventana_segundos
        for clave in [c for c, cola in self._eventos.items() if not cola or cola[-1] <= corte]:
            del self._eventos[clave]

    def verificar(self, origen: str, *, ahora: float | None = None) -> tuple[bool, int]:
        """Registra el intento si está permitido. Devuelve `(permitido, retry_after_segundos)`."""
        t = time.monotonic() if ahora is None else ahora
        clave = origen or "desconocido"
        with self._lock:
            self._limpiar_inactivas(t)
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
