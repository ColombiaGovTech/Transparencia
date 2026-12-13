"""Límites del inicio de sesión que no dependen de la cuenta.

El bloqueo por cuenta (cinco fallos, quince minutos) no basta: con una clave de
seis dígitos alguien puede probar claves comunes sobre muchos teléfonos sin pasar
nunca de cuatro fallos por cuenta. Por eso hay dos topes de fallos en una ventana
deslizante:

- por dirección IP (`seguridad.acceso.fallos_por_ip`, 20 en 15 minutos);
- global, de todas las direcciones (`fallos_globales`, 500 en 15 minutos).

Al pasar un tope, los intentos se rechazan con 429 sin tocar la base ni calcular
scrypt. Solo cuentan los fallos: un acierto no consume cupo.

La IP es `request.client.host`. Detrás de un proxy (Nginx o Cloudflare) uvicorn debe
arrancar con `--proxy-headers --forwarded-allow-ips=<ip del proxy>`; si no, todas las
peticiones parecen venir del proxy y el tope por IP se vuelve global.

Los contadores viven en la memoria del proceso: con varios procesos, cada uno
cuenta lo suyo. Para el MVP corre un solo proceso.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

from . import configuracion


class Limitador:
    """Fallos recientes por IP y en total, en una ventana deslizante."""

    def __init__(self, reloj: Callable[[], float] = time.monotonic) -> None:
        self._reloj = reloj
        self._lock = threading.Lock()
        self._por_ip: dict[str, deque[float]] = {}
        self._global: deque[float] = deque()

    def _purgar(self, cola: deque[float], desde: float) -> None:
        while cola and cola[0] <= desde:
            cola.popleft()

    def _ventana(self) -> tuple[float, dict[str, int]]:
        p = configuracion.acceso()
        return self._reloj() - p["ventana_limite_minutos"] * 60, p

    def excedido(self, ip: str) -> bool:
        """True si la IP o el total ya pasaron su tope de fallos en la ventana."""
        desde, p = self._ventana()
        with self._lock:
            self._purgar(self._global, desde)
            cola = self._por_ip.get(ip)
            if cola is not None:
                self._purgar(cola, desde)
                if not cola:
                    del self._por_ip[ip]
                    cola = None
            return len(self._global) >= p["fallos_globales"] or (
                cola is not None and len(cola) >= p["fallos_por_ip"]
            )

    def registrar_fallo(self, ip: str) -> None:
        ahora = self._reloj()
        with self._lock:
            self._global.append(ahora)
            self._por_ip.setdefault(ip, deque()).append(ahora)

    def reiniciar(self) -> None:
        with self._lock:
            self._por_ip.clear()
            self._global.clear()


LIMITADOR = Limitador()


# ------------------------------------------------- verificaciones simultáneas
# scrypt con N=2^17 usa 128 MiB por verificación, y el intento retiene una conexión
# del pool mientras verifica (la cuenta queda bloqueada con FOR UPDATE). El semáforo
# deja correr pocas a la vez; las demás esperan ANTES de pedir conexión.

_semaforo_lock = threading.Lock()
_semaforo: tuple[int, threading.BoundedSemaphore] | None = None


def semaforo_de_verificacion() -> threading.BoundedSemaphore:
    """Semáforo con el cupo configurado (`verificaciones_simultaneas`, 2 por defecto)."""
    global _semaforo
    cupo = configuracion.acceso()["verificaciones_simultaneas"]
    with _semaforo_lock:
        if _semaforo is None or _semaforo[0] != cupo:
            _semaforo = (cupo, threading.BoundedSemaphore(cupo))
        return _semaforo[1]
