from datetime import datetime, timezone

from fastapi import FastAPI, Response

from .config import get_config, settings_path
from .cors import CorsMiddleware

app = FastAPI(title="Transparencia API", version="0.1.0")
app.add_middleware(CorsMiddleware)


@app.get("/api/health")
def health(response: Response):
    config = get_config()
    response.headers["cache-control"] = "no-store"

    return {
        "status": "ok",
        "service": config.get("appName") or "Transparencia API",
        "environment": config.get("environment") or "local",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/hello")
def hello(response: Response):
    config = get_config()
    response.headers["cache-control"] = "no-store"

    return {
        "message": config.get("greeting") or "Hello World Colombia GovTech",
        "environment": config.get("environment") or "local",
        "configFile": str(settings_path()),
        "features": config.get("features") or {},
    }
