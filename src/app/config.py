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

_lock = threading.Lock()
_cache: tuple[float, dict[str, Any]] | None = None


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
        return dict(_DEFAULT_CONFIG)

    global _cache
    with _lock:
        if _cache is None or _cache[0] != mtime:
            data = json.loads(path.read_text(encoding="utf-8"))
            config = dict(_DEFAULT_CONFIG)
            config.update(data)
            _cache = (mtime, config)
        return _cache[1]


def allowed_origins() -> list[str]:
    cors = get_config().get("cors") or {}
    raw = cors.get("allowedOrigins")

    if isinstance(raw, list):
        return [origin for origin in raw if isinstance(origin, str)]

    if isinstance(raw, str):
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    return []
