"""Proceso trabajador de TRAZA (issue #49, ADR 0001).

Corre como segunda unidad de systemd por entorno (`transparencia-worker-<entorno>`)
con el mismo código y entorno virtual de la API. Procesa la cola de recálculo de puntajes
sin bloquear las peticiones HTTP (CL-5).

Uso:
    python -m app.trabajador [--una-vez] [--intervalo 10]
"""

from __future__ import annotations

import argparse
import logging
import signal
import threading
from types import FrameType

from .modulos.puntaje import trabajador as puntaje_trabajador
from .nucleo import configuracion, datos

log = logging.getLogger("traza.trabajador")

INTERVALO_DEFECTO_SEGUNDOS = 10.0


def ejecutar_ciclo(maximo: int = puntaje_trabajador.LOTE_POR_DEFECTO) -> dict[str, int]:
    """Ejecuta una pasada del trabajador de puntajes y devuelve el resumen numérico."""
    resumen = puntaje_trabajador.procesar_pendientes(maximo=maximo)
    return {
        "recalculados": resumen.recalculados,
        "expandidos": resumen.expandidos,
        "reintentados": resumen.reintentados,
        "descartados": resumen.descartados,
    }


def correr(
    *,
    intervalo: float = INTERVALO_DEFECTO_SEGUNDOS,
    una_vez: bool = False,
    detener: threading.Event | None = None,
) -> dict[str, int]:
    """Arranca el entorno de datos y procesa ciclos hasta recibir señal de parada."""
    configuracion.validar()
    datos.iniciar()
    evento = detener or threading.Event()

    def _parar(_signum: int, _frame: FrameType | None) -> None:
        log.info("Trabajador recibió señal de parada; cerrando limpiamente.")
        evento.set()

    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, _parar)
            except (OSError, ValueError):
                pass

    log.info("Trabajador iniciado (backend=%s, intervalo=%.1fs).", datos.backend_activo(), intervalo)
    ultimo = {"recalculados": 0, "expandidos": 0, "reintentados": 0, "descartados": 0}
    try:
        while True:
            ultimo = ejecutar_ciclo()
            if any(ultimo.values()):
                log.info("Ciclo trabajador: %s", ultimo)
            if una_vez or evento.is_set():
                break
            evento.wait(timeout=max(0.1, intervalo))
            if evento.is_set():
                break
    finally:
        datos.cerrar()
    return ultimo


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Proceso trabajador de TRAZA.")
    parser.add_argument("--una-vez", action="store_true", help="Ejecuta un solo ciclo y termina.")
    parser.add_argument(
        "--intervalo",
        type=float,
        default=INTERVALO_DEFECTO_SEGUNDOS,
        help="Segundos de espera entre ciclos (por defecto 10).",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    correr(intervalo=args.intervalo, una_vez=args.una_vez)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
