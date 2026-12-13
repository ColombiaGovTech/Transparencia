"""Inicialización idempotente de PostgreSQL para desarrollo local en Docker.

Aplica `deploy/postgres/roles.sql`, ejecuta `app.nucleo.migrar` y carga los
datos ficticios de `app.nucleo.datos.semilla`. Si `TRAZA_DATOS_BACKEND=json`,
no toca PostgreSQL y termina en 0.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg

from config_local import generar_configuracion

RUTA_ROLES = Path("/workspace/deploy/postgres/roles.sql")


def main() -> int:
    ruta_cfg, backend = generar_configuracion()
    if backend == "json":
        print("TRAZA_DATOS_BACKEND=json: se omite la inicialización de PostgreSQL.")
        return 0

    admin_url = os.environ.get("TRAZA_ADMIN_DATABASE_URL")
    if not admin_url:
        print("Falta TRAZA_ADMIN_DATABASE_URL para inicializar PostgreSQL.", file=sys.stderr)
        return 2

    print(f"Aplicando roles desde {RUTA_ROLES}...")
    roles_sql = RUTA_ROLES.read_text(encoding="utf-8")
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(roles_sql)

    sys.path.insert(0, "/workspace/src")
    from app.nucleo import migrar
    from app.nucleo.datos import semilla

    print("Aplicando migraciones...")
    codigo_migrar = migrar.main([])
    if codigo_migrar != 0:
        return codigo_migrar

    print(f"Cargando semillas ficticias con {ruta_cfg}...")
    return semilla.main([])


if __name__ == "__main__":
    raise SystemExit(main())
