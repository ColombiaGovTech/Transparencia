"""Genera la configuración de la API para Docker local desde appsettings.example.json.

Exclusivo para desarrollo local con datos ficticios: reutiliza la plantilla del
repositorio sin duplicar llaves ni introducir secretos.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

PLANTILLA = Path("/workspace/src/appsettings.example.json")
DESTINO = Path("/tmp/appsettings.docker.json")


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

    DESTINO.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.environ["APPSETTINGS_PATH"] = str(DESTINO)
    return DESTINO, backend
