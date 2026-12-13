"""Prepara el PostgreSQL desechable del CI en Windows o Linux.

Crea los roles compartidos, el dueño de las migraciones (NOSUPERUSER), la base
`traza`, las extensiones y los permisos. Espera a que el servidor esté listo.

Uso:
    CI_SUPERUSER_URL=postgresql://postgres:postgres_ci@127.0.0.1:55432/postgres \
        python scripts/preparar_postgres_ci.py
"""

from __future__ import annotations

import os
import sys
import time

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

URL = os.environ.get(
    "CI_SUPERUSER_URL",
    "postgresql://postgres:postgres_ci@127.0.0.1:55432/postgres",
)
OWNER = os.environ.get("CI_OWNER_ROL", "traza_admin_ci")
OWNER_CLAVE = os.environ.get("CI_OWNER_CLAVE", "traza_admin_ci")
CONEXION_CLAVE = os.environ.get("CI_CONEXION_CLAVE", "traza_conexion_ci")
DB = os.environ.get("CI_DB", "traza")


def conectar(url: str) -> psycopg.Connection:
    for intento in range(1, 31):
        try:
            return psycopg.connect(url, autocommit=True)
        except psycopg.OperationalError:
            if intento == 30:
                raise
            print(f"PostgreSQL no responde aún (intento {intento}/30); reintento en 2 s")
            time.sleep(2)
    raise AssertionError("inalcanzable")


def rol(conn: psycopg.Connection, nombre: str, atributos: str) -> None:
    existe = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (nombre,)).fetchone()
    if existe:
        conn.execute(
            sql.SQL("ALTER ROLE {} ").format(sql.Identifier(nombre)) + sql.SQL(atributos)
        )
    else:
        conn.execute(
            sql.SQL("CREATE ROLE {} ").format(sql.Identifier(nombre)) + sql.SQL(atributos)
        )


def _preparar() -> None:
    with conectar(URL) as conn:
        rol(conn, "traza_aplicacion", "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
        rol(conn, "traza_publico", "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
        rol(
            conn,
            "traza_conexion",
            "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT",
        )
        rol(conn, "traza_funciones", "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")

        conn.execute(
            sql.SQL("GRANT {}, {} TO {}").format(
                sql.Identifier("traza_aplicacion"),
                sql.Identifier("traza_publico"),
                sql.Identifier("traza_conexion"),
            )
        )

        rol(conn, OWNER, "LOGIN NOSUPERUSER CREATEDB CREATEROLE NOBYPASSRLS")
        conn.execute(
            sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                sql.Identifier(OWNER), sql.Literal(OWNER_CLAVE)
            )
        )
        conn.execute(
            sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                sql.Identifier("traza_conexion"), sql.Literal(CONEXION_CLAVE)
            )
        )

        for grupo in ("traza_funciones", "traza_conexion", "traza_aplicacion", "traza_publico"):
            sufijo = " WITH ADMIN OPTION" if grupo != "traza_funciones" else ""
            conn.execute(
                sql.SQL("GRANT {} TO {}{}").format(
                    sql.Identifier(grupo), sql.Identifier(OWNER), sql.SQL(sufijo)
                )
            )

        existe = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB,)).fetchone()
        if existe:
            conn.execute(
                sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                    sql.Identifier(DB), sql.Identifier(OWNER)
                )
            )
        else:
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER {}").format(
                    sql.Identifier(DB), sql.Identifier(OWNER)
                )
            )

    with psycopg.connect(make_conninfo(URL, dbname=DB), autocommit=True) as db:
        # PostGIS no es una extensión confiable: la instala el superusuario.
        db.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
        db.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        db.execute(
            sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(DB))
        )
        db.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(
                sql.Identifier(DB), sql.Identifier(OWNER), sql.Identifier("traza_conexion")
            )
        )
        db.execute(
            sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(OWNER))
        )

def main() -> int:
    for intento in range(1, 11):
        try:
            _preparar()
            print(f"CI PostgreSQL listo: {DB}, dueño {OWNER}, conexión traza_conexion")
            return 0
        except (psycopg.OperationalError, psycopg.errors.AdminShutdown):
            if intento == 10:
                raise
            print(f"PostgreSQL se reinició durante la preparación (intento {intento}/10); reintento en 2 s")
            time.sleep(2)
    return 1


if __name__ == "__main__":
    sys.exit(main())
