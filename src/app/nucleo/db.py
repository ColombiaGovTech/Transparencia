"""Conexión a PostgreSQL: pool de psycopg 3 y transacciones con claims.

La aplicación se conecta con `traza_conexion`, un rol que por sí mismo no lee
nada. Cada transacción asume el rol de aplicación con `SET LOCAL ROLE` y fija los
claims con `set_config(..., true)`: rol y claims valen solo hasta cerrar la
transacción, así que una conexión devuelta al pool no arrastra la identidad de
quien la usó antes.

Un rol aparte, `traza_publico`, solo lee lo publicado.

Este módulo solo lo usa el núcleo. Los módulos no ven la conexión: trabajan con
el repositorio de `nucleo.datos`.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import configuracion
from .claims import SIN_CLAIMS, Claims

ROL_APLICACION = "traza_aplicacion"
ROL_PUBLICO = "traza_publico"
ROL_CONEXION = "traza_conexion"

_lock = threading.Lock()
_pool: ConnectionPool | None = None


def crear_pool(url: str, pool_min: int = 1, pool_max: int = 5) -> ConnectionPool:
    """Crea un pool que no conecta hasta que alguien lo use (la base puede no existir aún)."""
    pool = ConnectionPool(
        url,
        min_size=pool_min,
        max_size=pool_max,
        kwargs={"row_factory": dict_row},
        timeout=10,
        open=False,
    )
    pool.open(wait=False)
    return pool


def obtener_pool() -> ConnectionPool:
    """Pool compartido, creado la primera vez que se pide con la configuración activa."""
    global _pool
    with _lock:
        if _pool is None:
            cfg = configuracion.database()
            if not cfg["url"]:
                raise configuracion.ConfigInvalida(["database.url"], [])
            _pool = crear_pool(cfg["url"], cfg["pool_min"], cfg["pool_max"])
        return _pool


def cerrar_pool() -> None:
    global _pool
    with _lock:
        pool, _pool = _pool, None
    if pool is not None:
        pool.close()


def _texto(valor: object) -> str:
    return "" if valor is None else str(valor)


@contextmanager
def _transaccion(rol: str, claims: Claims, pool: ConnectionPool | None) -> Iterator[psycopg.Connection]:
    with (pool or obtener_pool()).connection() as conn:
        with conn.transaction():
            conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(rol)))
            conn.execute(
                "SELECT set_config('traza.usuario_id', %s, true),"
                " set_config('traza.organizacion_id', %s, true),"
                " set_config('traza.rol', %s, true)",
                (_texto(claims.usuario_id), _texto(claims.organizacion_id), _texto(claims.rol)),
            )
            yield conn


@contextmanager
def transaccion(
    claims: Claims = SIN_CLAIMS, *, pool: ConnectionPool | None = None
) -> Iterator[psycopg.Connection]:
    """Transacción como rol de aplicación, con los claims de quien actúa.

    Confirma al salir sin error y revierte si hay una excepción.
    """
    with _transaccion(ROL_APLICACION, claims, pool) as conn:
        yield conn


@contextmanager
def lectura_publica(*, pool: ConnectionPool | None = None) -> Iterator[psycopg.Connection]:
    """Transacción como rol público: sin claims y solo lectura de lo publicado."""
    with _transaccion(ROL_PUBLICO, SIN_CLAIMS, pool) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        yield conn
