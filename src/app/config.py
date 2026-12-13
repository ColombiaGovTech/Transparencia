import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

_DEFAULT_CONFIG: dict[str, Any] = {
    "environment": "local",
    "appName": "Transparencia API",
    "greeting": "Hello World Colombia GovTech",
    "features": {"debug": True},
    "cors": {"allowedOrigins": ["http://localhost:5173"]},
}

# Solo se usan cuando NO existe appsettings.json (ejecución local sin archivo).
# Con archivo, estas claves deben venir en el archivo: así una llave que falta en
# un despliegue se detecta al arrancar y no se rellena en silencio con un valor
# de ejemplo. Las llaves son de ejemplo y nunca sirven para datos reales.
_DEFAULT_SIN_ARCHIVO: dict[str, Any] = {
    "datos": {"backend": "json", "json_persistir": False, "json_ruta_estado": ""},
    "database": {
        "url": "postgresql://traza_conexion:traza_conexion_local@127.0.0.1:54340/traza",
        "pool_min": 1,
        "pool_max": 5,
    },
    "seguridad": {
        "sesion_simulada": True,
        "seudonimo": {
            "version_activa": 1,
            "llaves": {"1": "RUpFTVBMTy1JTlNFR1VSTy1OTy1VU0FSLWhtYWMtc2V1ZG9uaW1vLXYx"},
        },
        "cifrado": {
            "version_activa": 1,
            "llaves": {"1": "RUpFTVBMTy1JTlNFR1VSTy1jaWZyYWRvLXYxLTAwMDA="},
        },
        "indice_ciego": {
            "version_activa": 1,
            "llaves": {"1": "RUpFTVBMTy1JTlNFR1VSTy1OTy1VU0FSLWluZGljZS1jaWVnby12MQ=="},
        },
        "sesion": {
            "version_activa": 1,
            "llaves": {"1": "RUpFTVBMTy1JTlNFR1VSTy1OTy1VU0FSLWZpcm1hLXNlc2lvbi12MQ=="},
        },
    },
}

_lock = threading.Lock()
_cache: tuple[str, float, dict[str, Any]] | None = None


def settings_path() -> Path:
    configured = os.getenv("APPSETTINGS_PATH")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent.parent / "appsettings.json"


def get_config() -> dict[str, Any]:
    """Lee appsettings.json y lo recarga si cambia el mtime."""
    path = settings_path()
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        if os.getenv("APPSETTINGS_PATH"):
            raise FileNotFoundError(f"No se encontró appsettings.json en {path}")
        return copy.deepcopy({**_DEFAULT_CONFIG, **_DEFAULT_SIN_ARCHIVO})

    global _cache
    key = str(path)
    with _lock:
        # La caché se identifica por ruta y fecha: dos archivos distintos con la
        # misma fecha de modificación no deben confundirse.
        if _cache is None or _cache[0] != key or _cache[1] != mtime:
            data = json.loads(path.read_text(encoding="utf-8"))
            config = dict(_DEFAULT_CONFIG)
            config.update(data)
            _cache = (key, mtime, config)
        return _cache[2]


def allowed_origins() -> list[str]:
    cors = get_config().get("cors") or {}
    raw = cors.get("allowedOrigins")

    if isinstance(raw, list):
        return [origin for origin in raw if isinstance(origin, str)]

    if isinstance(raw, str):
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    return []
