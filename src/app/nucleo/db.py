"""Conexión a PostgreSQL: pool de psycopg 3 y transacciones con claims.

La aplicación se conecta con `traza_conexion`, un rol que por sí mismo no lee
nada. Cada transacción asume el rol de aplicación con `SET LOCAL ROLE` y fija los
claims con `set_config(..., true)`: rol y claims valen solo hasta cerrar la
transacción, así que una conexión devuelta al pool no arrastra la identidad de
quien la usó antes.

Un rol aparte, `traza_publico`, solo lee lo publicado.

Este es el ÚNICO punto del código que fija el rol y los claims (CA-9). Una prueba
(`test_claims.py`) busca `set_config`, `SET ROLE`, `RESET ROLE` y afines en el resto
de la aplicación y en las migraciones, y falla si los encuentra. Es una búsqueda de
texto: frena el error común, no a quien arme la instrucción por partes.

Además, antes de confirmar cada transacción se comprueba que el rol y los claims
siguen siendo los que se fijaron al abrirla; si no, se revierte entera con
`ClaimsAlterados`. Es defensa en profundidad: compara el estado final, así que no
detecta un cambio que se deshaga antes de confirmar. La barrera principal es que
los módulos nunca reciben la conexión, solo el repositorio de `nucleo.datos`.
Al volver al pool, la conexión se limpia (`RESET ROLE`, `RESET ALL`): aunque algo
dejara un valor de sesión, la siguiente transacción no lo hereda (CA-8).

Este módulo solo lo usa el núcleo. Los módulos no ven la conexión: trabajan con
el repositorio de `nucleo.datos`.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg.pq import TransactionStatus
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import configuracion
from .claims import SIN_CLAIMS, Claims

ROL_APLICACION = "traza_aplicacion"
ROL_PUBLICO = "traza_publico"
ROL_CONEXION = "traza_conexion"

_FIJAR_CLAIMS = (
    "SELECT set_config('traza.usuario_id', %s, true),"
    " set_config('traza.organizacion_id', %s, true),"
    " set_config('traza.rol', %s, true)"
)
_LEER_IDENTIDAD = (
    "SELECT current_user::text AS rol,"
    " coalesce(current_setting('traza.usuario_id', true), '') AS usuario_id,"
    " coalesce(current_setting('traza.organizacion_id', true), '') AS organizacion_id,"
    " coalesce(current_setting('traza.rol', true), '') AS claim_rol"
)

_lock = threading.Lock()


class ClaimsAlterados(RuntimeError):
    """El rol o los claims cambiaron dentro de la transacción: se revierte entera."""
_pool: ConnectionPool | None = None


def _limpiar_conexion(conn: psycopg.Connection) -> None:
    """Al volver al pool: ningún rol ni valor de sesión pasa a quien la use después."""
    conn.execute("RESET ROLE")
    conn.execute("RESET ALL")
    conn.commit()


def crear_pool(url: str, pool_min: int = 1, pool_max: int = 5) -> ConnectionPool:
    """Crea un pool que no conecta hasta que alguien lo use (la base puede no existir aún)."""
    pool = ConnectionPool(
        url,
        min_size=pool_min,
        max_size=pool_max,
        kwargs={"row_factory": dict_row},
        timeout=10,
        reset=_limpiar_conexion,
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
    fijados = (_texto(claims.usuario_id), _texto(claims.organizacion_id), _texto(claims.rol))
    esperado = {"rol": rol, "usuario_id": fijados[0], "organizacion_id": fijados[1], "claim_rol": fijados[2]}
    with (pool or obtener_pool()).connection() as conn:
        with conn.transaction():
            conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(rol)))
            conn.execute(_FIJAR_CLAIMS, fijados)
            yield conn
            # Una transacción abortada no confirma nada: no hay qué comprobar.
            if conn.info.transaction_status == TransactionStatus.INERROR:
                return
            # Antes de confirmar: la identidad con la que se trabajó es la que se fijó.
            actual = conn.cursor(row_factory=dict_row).execute(_LEER_IDENTIDAD).fetchone()
            if actual != esperado:
                raise ClaimsAlterados(
                    "El rol o los claims cambiaron dentro de la transacción; se revierte. "
                    "Solo nucleo/db.py los fija, al abrirla."
                )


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
