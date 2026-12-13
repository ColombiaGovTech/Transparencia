"""Administra el número de WhatsApp en Kapso y su webhook (ADR 0023).

Uso:
    python -m app.modulos.conversacion.kapso_webhook --numero
    python -m app.modulos.conversacion.kapso_webhook --info
    python -m app.modulos.conversacion.kapso_webhook --url https://api.arkoiot.com

`--numero` y `--info` solo leen: sirven para probar la llave sin enviar mensajes. `--url` registra
en Kapso el webhook `/api/conversacion/kapso/webhook` con el secreto de firma configurado.
La llave, el número y el secreto salen de `conversacion.kapso` en appsettings.json o de
`KAPSO_API_KEY`, `KAPSO_PHONE_NUMBER_ID` y `KAPSO_WEBHOOK_SECRET`. La salida nunca incluye la
llave ni el secreto.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import kapso


def _imprimir(datos: Any) -> None:
    print(json.dumps(datos, ensure_ascii=False, indent=2, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Administra el canal WhatsApp por Kapso de TRAZA.")
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--numero", action="store_true", help="Muestra los datos del número (solo lectura).")
    grupo.add_argument("--info", action="store_true", help="Lista los webhooks registrados (solo lectura).")
    grupo.add_argument("--url", help="URL pública HTTPS de la API (se le agrega la ruta del webhook).")
    args = parser.parse_args(argv)

    try:
        if args.numero:
            _imprimir(kapso.informacion_numero())
        elif args.info:
            _imprimir(kapso.listar_webhooks())
        else:
            _imprimir(kapso.registrar_webhook(args.url))
    except kapso.ErrorKapso as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
