"""Long polling de Telegram Bot API solo para desarrollo local (ADR 0014, issue #97).

Permite probar el bot real desde cualquier celular contra la API local sin exponer
ningún túnel HTTPS ni configurar webhook. Se activa únicamente cuando:
  - `environment == "local"`
  - `conversacion.telegram.polling == true`
  - `conversacion.telegram.bot_token` contiene un token real.

Fuera de `local` (staging/production) nunca arranca; esos entornos usan el webhook.
"""

from __future__ import annotations

import logging
import threading
import time

from . import rutas, telegram

logger = logging.getLogger("traza.telegram")

_lock = threading.Lock()
_detener = threading.Event()
_hilo: threading.Thread | None = None


def _ciclo_polling(cfg: telegram.ConfiguracionTelegram) -> None:
    try:
        telegram.eliminar_webhook(config=cfg)
    except telegram.ErrorTelegram as exc:
        logger.warning("No se pudo limpiar webhook previo de Telegram: %s", exc)

    offset: int | None = None
    logger.info("Long polling de Telegram activo en entorno local.")
    while not _detener.is_set():
        try:
            updates = telegram.obtener_actualizaciones(offset=offset, timeout=20, config=cfg)
        except telegram.ErrorTelegram as exc:
            logger.warning("Error consultando actualizaciones de Telegram: %s", exc)
            _detener.wait(3.0)
            continue
        for item in updates:
            raw_id = item.get("update_id")
            if isinstance(raw_id, int) and not isinstance(raw_id, bool):
                offset = raw_id + 1
            try:
                rutas.procesar_actualizacion_telegram(item, cfg=cfg, enviar=True)
            except Exception as exc:  # noqa: BLE001 - un mensaje fallido no detiene el ciclo local
                logger.warning("Error procesando actualización de Telegram: %s", exc)


def iniciar_si_aplica() -> bool:
    """Inicia el hilo de polling local si corresponde; devuelve True si arrancó."""
    global _hilo
    cfg = telegram.configuracion_telegram()
    if not cfg.polling_activo:
        return False
    with _lock:
        if _hilo is not None and _hilo.is_alive():
            return True
        _detener.clear()
        _hilo = threading.Thread(
            target=_ciclo_polling,
            args=(cfg,),
            name="traza-telegram-polling",
            daemon=True,
        )
        _hilo.start()
        return True


def detener() -> None:
    """Solicita detener el hilo de polling local."""
    global _hilo
    _detener.set()
    with _lock:
        hilo, _hilo = _hilo, None
    if hilo is not None and hilo.is_alive():
        hilo.join(timeout=2.0)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from ...nucleo import datos
    from . import iniciar

    datos.iniciar()
    iniciar()
    if not iniciar_si_aplica():
        logger.error(
            "El polling de Telegram no está activo: revisa TELEGRAM_BOT_TOKEN, TELEGRAM_POLLING=true y environment=local."
        )
        return 1
    try:
        while not _detener.is_set():
            time.sleep(1.0)
    except KeyboardInterrupt:
        detener()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
