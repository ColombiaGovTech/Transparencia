"""Límites del inicio de sesión que no dependen del bloqueo por cuenta.

El bloqueo por cuenta (cinco fallos, quince minutos) no basta: con una clave de
seis dígitos alguien puede probar claves comunes sobre muchos teléfonos sin pasar
nunca de cuatro fallos por cuenta, y una cuenta válida podría repetir inicios sin
fin (cada uno cuesta un scrypt de 128 MiB y una fila de sesión). Por eso, en una
ventana deslizante (`ventana_limite_minutos`, 15):

- fallos por cliente (`fallos_por_ip`, 20): al pasarlos, 429 para ese cliente;
- inicios exitosos por cliente (`exitos_por_ip`, 30) y por cuenta
  (`exitos_por_cuenta`, 10): al pasarlos, 429;
- fallos de todos los clientes (`fallos_globales`, 500): NO rechaza a nadie. Pasado
  el umbral, cada intento espera una demora que crece con el exceso, hasta
  `demora_maxima_segundos` (5). Un 429 para todos dejaría a los comerciantes sin
  entrar con solo 25 clientes atacando.

Un "cliente" es la dirección IPv4, o la red /64 en IPv6 (una sola conexión IPv6
suele tener millones de direcciones). La IP sale de `ip_cliente`: detrás de un
proxy confiable (Cloudflare) se lee su cabecera, nunca la de cualquiera.

La cuenta se identifica por su índice ciego, no por el teléfono ni el correo.
Los contadores viven en la memoria del proceso: con varios procesos, cada uno
cuenta lo suyo. Para el MVP corre un solo proceso.
"""

from __future__ import annotations

import asyncio
import ipaddress
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import Request

from . import configuracion

FALLO_IP = "fallo_ip"
EXITO_IP = "exito_ip"
EXITO_CUENTA = "exito_cuenta"
_GLOBAL = "fallo_global"


class Limitador:
    """Eventos recientes por categoría y clave, en una ventana deslizante."""

    def __init__(self, reloj: Callable[[], float] = time.monotonic) -> None:
        self._reloj = reloj
        self._lock = threading.Lock()
        self._colas: dict[tuple[str, str], deque[float]] = {}

    def _contar(self, categoria: str, clave: str, desde: float) -> int:
        cola = self._colas.get((categoria, clave))
        if cola is None:
            return 0
        while cola and cola[0] <= desde:
            cola.popleft()
        if not cola:
            del self._colas[(categoria, clave)]
            return 0
        return len(cola)

    def _desde(self) -> float:
        return self._reloj() - configuracion.acceso()["ventana_limite_minutos"] * 60

    def excedido(self, cliente: str, cuentas: list[str]) -> bool:
        """True si el cliente o alguna de las cuentas pasaron un tope que rechaza (429)."""
        p, desde = configuracion.acceso(), self._desde()
        with self._lock:
            if self._contar(FALLO_IP, cliente, desde) >= p["fallos_por_ip"]:
                return True
            if self._contar(EXITO_IP, cliente, desde) >= p["exitos_por_ip"]:
                return True
            return any(self._contar(EXITO_CUENTA, c, desde) >= p["exitos_por_cuenta"] for c in cuentas)

    def demora(self) -> float:
        """Segundos de espera por el exceso global de fallos; 0 bajo el umbral."""
        p, desde = configuracion.acceso(), self._desde()
        with self._lock:
            fallos = self._contar(_GLOBAL, "", desde)
        if fallos < p["fallos_globales"]:
            return 0.0
        return min(float(p["demora_maxima_segundos"]), 0.5 * fallos / p["fallos_globales"])

    def registrar_fallo(self, cliente: str) -> None:
        self._registrar((FALLO_IP, cliente), (_GLOBAL, ""))

    def registrar_exito(self, cliente: str, cuenta: str) -> None:
        self._registrar((EXITO_IP, cliente), (EXITO_CUENTA, cuenta))

    def _registrar(self, *claves: tuple[str, str]) -> None:
        ahora = self._reloj()
        with self._lock:
            for clave in claves:
                self._colas.setdefault(clave, deque()).append(ahora)

    def reiniciar(self) -> None:
        with self._lock:
            self._colas.clear()


LIMITADOR = Limitador()


# ---------------------------------------------------------- IP del cliente

def agrupar_cliente(ip: str) -> str:
    """IPv4 tal cual; IPv6 por su red /64; una IPv4 dentro de IPv6 vuelve a ser IPv4."""
    try:
        direccion = ipaddress.ip_address(ip.strip())
    except ValueError:
        return ip or "desconocida"
    if isinstance(direccion, ipaddress.IPv6Address):
        if direccion.ipv4_mapped is not None:
            return str(direccion.ipv4_mapped)
        return str(ipaddress.ip_network(f"{direccion}/64", strict=False))
    return str(direccion)


def ip_cliente(request: Request) -> str:
    """IP de quien hace la petición, ya agrupada.

    Con `red.cabecera_ip_cliente` (por ejemplo "CF-Connecting-IP") y
    `red.proxies_confiables` (los rangos de Cloudflare), la cabecera se usa solo si
    la conexión llega desde uno de esos rangos; si no, cualquiera podría escribirla.
    Sin esas llaves, la IP de la conexión.
    """
    directa = request.client.host if request.client else "desconocida"
    cabecera, redes = configuracion.red()
    if cabecera and redes:
        try:
            origen = ipaddress.ip_address(directa)
        except ValueError:
            origen = None
        if origen is not None and any(origen in red for red in redes):
            valor = (request.headers.get(cabecera) or "").split(",")[0].strip()
            try:
                return agrupar_cliente(str(ipaddress.ip_address(valor)))
            except ValueError:
                pass
    return agrupar_cliente(directa)


# ------------------------------------------------- verificaciones simultáneas
# scrypt con N=2^17 usa 128 MiB por verificación, y el intento retiene una conexión
# del pool mientras verifica (la cuenta queda bloqueada con FOR UPDATE). Los
# semáforos dejan correr pocas a la vez; las demás esperan ANTES de pedir conexión.
# La ruta HTTP usa el asíncrono (esperar no ocupa un hilo); el de hilos es para
# quien llama `nucleo.sesion.iniciar` directamente.

_lock_semaforos = threading.Lock()
_hilos: tuple[int, threading.BoundedSemaphore] | None = None
_asincronos: dict[int, tuple[int, asyncio.Semaphore]] = {}


def semaforo_de_verificacion() -> threading.BoundedSemaphore:
    global _hilos
    cupo = configuracion.acceso()["verificaciones_simultaneas"]
    with _lock_semaforos:
        if _hilos is None or _hilos[0] != cupo:
            _hilos = (cupo, threading.BoundedSemaphore(cupo))
        return _hilos[1]


def semaforo_asincrono() -> asyncio.Semaphore:
    """Semáforo del bucle de eventos en curso, con el cupo configurado."""
    cupo = configuracion.acceso()["verificaciones_simultaneas"]
    bucle = id(asyncio.get_running_loop())
    with _lock_semaforos:
        actual = _asincronos.get(bucle)
        if actual is None or actual[0] != cupo:
            actual = (cupo, asyncio.Semaphore(cupo))
            _asincronos[bucle] = actual
        return actual[1]
