"""Genera la configuración de la API para Docker local desde appsettings.example.json.

Exclusivo para desarrollo local con datos ficticios: reutiliza la plantilla del
repositorio sin duplicar llaves ni introducir secretos. Permite inyectar llaves
locales opcionales (Telegram, Kapso, Anthropic, Azure AI Speech) desde `.env.local` sin
imprimir jamás sus valores.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

PLANTILLA = Path("/workspace/src/appsettings.example.json")
DESTINO = Path("/tmp/appsettings.docker.json")

_MAPEO_CONVERSACION: tuple[tuple[str, str, str], ...] = (
    ("ANTHROPIC_API_KEY", "extraccion", "llave"),
    ("ANTHROPIC_MODEL", "extraccion", "modelo"),
    ("AZURE_SPEECH_KEY", "voz", "llave"),
    ("AZURE_SPEECH_REGION", "voz", "region"),
    ("TELEGRAM_BOT_TOKEN", "telegram", "bot_token"),
    ("TELEGRAM_WEBHOOK_SECRET", "telegram", "webhook_secret"),
    ("WHATSAPP_VERIFY_TOKEN", "whatsapp", "verify_token"),
    ("WHATSAPP_APP_SECRET", "whatsapp", "app_secret"),
    ("KAPSO_API_KEY", "kapso", "api_key"),
    ("KAPSO_PHONE_NUMBER_ID", "kapso", "phone_number_id"),
    ("KAPSO_WEBHOOK_SECRET", "kapso", "webhook_secret"),
)


def _leer_booleano(valor: str) -> bool:
    return valor.strip().lower() in ("1", "true", "yes", "si", "sí", "on")


def generar_configuracion() -> tuple[Path, str]:
    """Escribe `/tmp/appsettings.docker.json` y exporta `APPSETTINGS_PATH`."""
    datos: dict[str, Any] = json.loads(PLANTILLA.read_text(encoding="utf-8"))

    backend = os.environ.get("TRAZA_DATOS_BACKEND", "postgres").strip().lower()
    if backend not in ("postgres", "json"):
        raise ValueError(
            f"TRAZA_DATOS_BACKEND debe ser 'postgres' o 'json' (recibido: {backend!r})."
        )

    datos.setdefault("datos", {})["backend"] = backend

    database_url = os.environ.get("TRAZA_DATABASE_URL")
    if database_url:
        datos.setdefault("database", {})["url"] = database_url

    origenes = os.environ.get("TRAZA_CORS_ORIGINS")
    if origenes:
        datos.setdefault("cors", {})["allowedOrigins"] = [
            origen.strip() for origen in origenes.split(",") if origen.strip()
        ]

    conversacion = datos.setdefault("conversacion", {})
    canal_env = os.environ.get("TRAZA_CANAL_MENSAJERIA", "").strip().lower()
    if canal_env:
        conversacion["canal_mensajeria"] = canal_env
    for env_var, seccion, clave in _MAPEO_CONVERSACION:
        valor = os.environ.get(env_var, "").strip()
        if valor:
            conversacion.setdefault(seccion, {})[clave] = valor

    polling_env = os.environ.get("TELEGRAM_POLLING", "").strip()
    token_telegram = conversacion.get("telegram", {}).get("bot_token", "")
    secret_telegram = conversacion.get("telegram", {}).get("webhook_secret", "")
    if polling_env:
        conversacion.setdefault("telegram", {})["polling"] = _leer_booleano(polling_env)
    elif token_telegram and not secret_telegram:
        conversacion.setdefault("telegram", {})["polling"] = True

    DESTINO.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.environ["APPSETTINGS_PATH"] = str(DESTINO)
    return DESTINO, backend
