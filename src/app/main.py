import importlib
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Response

from .config import get_config, settings_path
from .cors import CorsMiddleware
from .nucleo import configuracion, datos
from .nucleo.modulos import MODULOS

log = logging.getLogger("traza")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Si falta una clave obligatoria la API se detiene y nombra solo las claves.
    configuracion.validar()
    # En modo JSON carga y valida los datos simulados; en modo postgres el pool
    # se abre perezosamente, así que arrancar no exige la base.
    datos.iniciar()
    for nombre in MODULOS:
        iniciar = getattr(importlib.import_module(f"app.modulos.{nombre}"), "iniciar", None)
        if callable(iniciar):
            iniciar()
    log.info("Datos: backend %s", datos.backend_activo())
    yield
    datos.cerrar()


def crear_app() -> FastAPI:
    app = FastAPI(title="Transparencia API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CorsMiddleware)

    # Cada módulo monta su router bajo /api/<módulo>. La lista vive en nucleo.modulos,
    # así que agregar rutas a un módulo no toca este archivo.
    for nombre in MODULOS:
        rutas = importlib.import_module(f"app.modulos.{nombre}.rutas")
        app.include_router(rutas.router, prefix=f"/api/{nombre}")

    @app.get("/api/health")
    def health(response: Response):
        config = get_config()
        response.headers["cache-control"] = "no-store"

        return {
            "status": "ok",
            "service": config.get("appName") or "Transparencia API",
            "environment": config.get("environment") or "local",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "datos": {"backend": datos.backend_activo()},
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

    return app


app = crear_app()
