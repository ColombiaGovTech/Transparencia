"""Arranque de la API FastAPI para desarrollo local en Docker."""

from __future__ import annotations

import os
import sys

from config_local import generar_configuracion


def main() -> None:
    ruta_cfg, backend = generar_configuracion()
    print(f"Iniciando TRAZA API en Docker local (backend={backend}, config={ruta_cfg})", flush=True)
    os.execvp(
        sys.executable,
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            "5001",
            "--reload",
        ],
    )


if __name__ == "__main__":
    main()
