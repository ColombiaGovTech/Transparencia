"""Fixtures comunes. Las pruebas que necesitan PostgreSQL viven en conftest_db.py."""

from __future__ import annotations

import base64
import copy
import itertools
import json
import os
from pathlib import Path
from typing import Any

import pytest

SRC = Path(__file__).resolve().parent.parent
_contador = itertools.count()


def llave_aleatoria(longitud: int = 32) -> str:
    return base64.b64encode(os.urandom(longitud)).decode()


def config_de_prueba(**cambios: Any) -> dict[str, Any]:
    """Configuración completa con llaves aleatorias (nunca las de ejemplo)."""
    config: dict[str, Any] = {
        "environment": "test",
        "appName": "Transparencia API (pruebas)",
        "greeting": "hola",
        "features": {"debug": True},
        "cors": {"allowedOrigins": ["http://localhost:5173"]},
        "datos": {"backend": "json", "json_persistir": False, "json_ruta_estado": ""},
        "database": {"url": "postgresql://x:y@127.0.0.1:1/z", "pool_min": 1, "pool_max": 2},
        "seguridad": {
            "sesion_simulada": True,
            "seudonimo": {"version_activa": 1, "llaves": {"1": llave_aleatoria(32)}},
            "cifrado": {"version_activa": 1, "llaves": {"1": llave_aleatoria(32)}},
        },
    }
    for ruta, valor in cambios.items():
        destino = config
        partes = ruta.split("__")
        for parte in partes[:-1]:
            destino = destino.setdefault(parte, {})
        destino[partes[-1]] = valor
    return config


@pytest.fixture
def escribir_config(tmp_path, monkeypatch):
    """Escribe un appsettings.json de prueba, lo activa y devuelve su ruta."""

    def _escribir(config: dict[str, Any] | None = None, **cambios: Any) -> Path:
        contenido = copy.deepcopy(config) if config is not None else config_de_prueba(**cambios)
        ruta = tmp_path / f"appsettings-{next(_contador)}.json"
        ruta.write_text(json.dumps(contenido), encoding="utf-8")
        monkeypatch.setenv("APPSETTINGS_PATH", str(ruta))
        return ruta

    return _escribir


@pytest.fixture(autouse=True)
def config_activa(escribir_config):
    """Todas las pruebas arrancan con una configuración válida y llaves propias."""
    return escribir_config()
