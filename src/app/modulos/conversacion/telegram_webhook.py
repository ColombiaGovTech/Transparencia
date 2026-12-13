"""Apunta el bot de Telegram a la API desplegada (ADR 0014).

Uso:
    python -m app.modulos.conversacion.telegram_webhook --info
    python -m app.modulos.conversacion.telegram_webhook --url https://api.arkoiot.com
    python -m app.modulos.conversacion.telegram_webhook --eliminar

El token y el secreto salen de `conversacion.telegram` en appsettings.json o de
`TELEGRAM_BOT_TOKEN` y `TELEGRAM_WEBHOOK_SECRET`. La salida nunca incluye el token.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from . import telegram


def _configuracion() -> telegram.ConfiguracionTelegram:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    secreto = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if token and secreto:
        return telegram.ConfiguracionTelegram(bot_token=token, webhook_secret=secreto)
    return telegram.configuracion_telegram()


def _imprimir(datos: dict[str, Any]) -> None:
    print(json.dumps(datos, ensure_ascii=False, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Administra el webhook del bot de Telegram de TRAZA.")
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--url", help="URL pública de la API (se le agrega la ruta del webhook).")
    grupo.add_argument("--info", action="store_true", help="Muestra el webhook registrado en Telegram.")
    grupo.add_argument("--eliminar", action="store_true", help="Elimina el webhook registrado.")
    args = parser.parse_args(argv)

    try:
        cfg = _configuracion()
        if args.info:
            _imprimir(telegram.informacion_webhook(config=cfg))
        elif args.eliminar:
            telegram.eliminar_webhook(config=cfg)
            _imprimir({"eliminado": True})
        else:
            _imprimir(telegram.registrar_webhook(args.url, config=cfg))
    except telegram.ErrorTelegram as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
