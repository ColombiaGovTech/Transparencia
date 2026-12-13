"""Fixtures comunes. Las pruebas que necesitan PostgreSQL viven en conftest_db.py."""

from __future__ import annotations

import base64
import copy
import itertools
import json
import os
import uuid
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
            "indice_ciego": {"version_activa": 1, "llaves": {"1": llave_aleatoria(32)}},
            "sesion": {"version_activa": 1, "llaves": {"1": llave_aleatoria(32)}},
            # scrypt barato solo en pruebas; el valor real lo fija appsettings (2^17).
            "acceso": {"scrypt_n": 1024},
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


# ------------------------------------------------------------------ datos base

@pytest.fixture(autouse=True)
def datos_reiniciados():
    """Cada prueba arranca sin almacén activo, para que lea su propia configuración."""
    from app.nucleo import datos, eventos, limite

    datos.reiniciar()
    eventos.limpiar_suscripciones()
    limite.LIMITADOR.reiniciar()
    yield
    datos.reiniciar()
    eventos.limpiar_suscripciones()


@pytest.fixture(scope="session")
def semilla():
    from app.nucleo.datos.semilla import leer_semilla

    return leer_semilla()


class Ids:
    """Identificadores de la semilla ficticia, por nombre."""

    def __init__(self, semilla):
        orgs = {f["nombre"].split()[0]: f["id"] for f in semilla["organizacion"]}
        self.org_a, self.org_b = orgs["Alcaldía"], orgs["Fundación"]
        self.usuarios = {f["nombre_visible"].split()[0] + "_" + f["rol"]: f for f in semilla["usuario_organizacion"]}
        juan, marta, pedro = (f["id"] for f in semilla["beneficiario"])
        self.juan, self.marta, self.pedro = juan, marta, pedro
        self.entregador = semilla["entregador"][0]["id"]
        self.entregas = {f["beneficiario_id"]: f["id"] for f in semilla["entrega"]}
        self.zonas = [f["codigo"] for f in semilla["zona"]]
        self.programa_a = next(f["id"] for f in semilla["programa"] if f["organizacion_id"] == self.org_a)
        self.jornada = semilla["jornada"][0]["id"]
        self.negocios = {f["beneficiario_id"]: f["id"] for f in semilla["negocio"]}


@pytest.fixture(scope="session")
def ids(semilla) -> Ids:
    return Ids(semilla)


@pytest.fixture(scope="session")
def personas(semilla, ids):
    """Claims de cada persona ficticia de la semilla."""
    from uuid import UUID

    from app.nucleo.claims import Claims

    def claims(rol: str, org: str, prefijo: str) -> Claims:
        fila = next(
            f for f in semilla["usuario_organizacion"]
            if f["rol"] == rol and f["organizacion_id"] == org and f["nombre_visible"].startswith(prefijo)
        )
        return Claims(UUID(fila["usuario_id"]), UUID(fila["organizacion_id"]), rol)

    return {
        "admin_a": claims("admin", ids.org_a, "Admin"),
        "entidad_a": claims("entidad", ids.org_a, "Analista"),
        "entidad_b": claims("entidad", ids.org_b, "Analista"),
        "entregador_a": claims("entregador", ids.org_a, "Entregador"),
        "comerciante_a": claims("comerciante", ids.org_a, "Juan"),
    }


# ------------------------------------------------------------------ PostgreSQL

URL_SERVIDOR = os.environ.get("TRAZA_TEST_ADMIN_URL", "postgresql://traza_admin:traza_admin_local@127.0.0.1:54340/postgres")
CLAVE_CONEXION = os.environ.get("TRAZA_TEST_CONEXION_CLAVE", "traza_conexion_local")
PREFIJO_BASES = "traza_test_"


class BasePg:
    """Una base PostgreSQL desechable creada para una prueba."""

    def __init__(self, nombre: str, url_servidor: str) -> None:
        from psycopg.conninfo import make_conninfo

        self.nombre = nombre
        self.conninfo_admin = make_conninfo(url_servidor, dbname=nombre)
        self.conninfo_conexion = make_conninfo(url_servidor, dbname=nombre, user="traza_conexion", password=CLAVE_CONEXION)

    def admin(self):
        import psycopg

        return psycopg.connect(self.conninfo_admin, autocommit=True)

    def conexion(self):
        import psycopg

        return psycopg.connect(self.conninfo_conexion, autocommit=True)


def _crear_base(servidor: str, nombre: str, plantilla: str | None = None) -> None:
    import psycopg
    from psycopg import sql

    assert nombre.startswith(PREFIJO_BASES)
    with psycopg.connect(servidor, autocommit=True) as conn:
        consulta = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nombre))
        if plantilla:
            consulta += sql.SQL(" TEMPLATE {}").format(sql.Identifier(plantilla))
        conn.execute(consulta)


def _soltar_base(servidor: str, nombre: str) -> None:
    """Quita una base desechable de pruebas. Solo acepta nombres de pruebas propias."""
    import psycopg
    from psycopg import sql

    assert nombre.startswith(PREFIJO_BASES), f"No se suelta una base que no es de pruebas: {nombre}"
    with psycopg.connect(servidor, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nombre)))


@pytest.fixture(scope="session")
def servidor_pg() -> str:
    import psycopg

    try:
        psycopg.connect(URL_SERVIDOR, connect_timeout=3).close()
    except psycopg.OperationalError as exc:
        pytest.skip(
            "PostgreSQL no está disponible en la URL de TRAZA_TEST_ADMIN_URL "
            f"({exc.__class__.__name__}). Levántelo con `make db-up` y vuelva a correr."
        )
    return URL_SERVIDOR


@pytest.fixture(scope="session")
def plantilla_pg(servidor_pg, semilla):
    """Base migrada y sembrada, usada como plantilla para clonar una por prueba."""
    from app.nucleo.datos.postgres_store import cargar_semilla
    from app.nucleo.migrar import migrar

    nombre = f"{PREFIJO_BASES}tpl_{uuid.uuid4().hex[:8]}"
    _crear_base(servidor_pg, nombre)
    try:
        base = BasePg(nombre, servidor_pg)
        with base.admin() as conn:
            migrar(conn, clave_conexion=CLAVE_CONEXION)
            cargar_semilla(conn, semilla)
        yield nombre
    finally:
        _soltar_base(servidor_pg, nombre)


@pytest.fixture
def base_pg(servidor_pg, plantilla_pg):
    """Clon desechable de la plantilla, con un pool del rol de conexión."""
    from app.nucleo import db

    nombre = f"{PREFIJO_BASES}{uuid.uuid4().hex[:10]}"
    _crear_base(servidor_pg, nombre, plantilla_pg)
    base = BasePg(nombre, servidor_pg)
    base.pool = db.crear_pool(base.conninfo_conexion, 1, 4)
    try:
        yield base
    finally:
        base.pool.close()
        _soltar_base(servidor_pg, nombre)


@pytest.fixture
def base_vacia_pg(servidor_pg):
    """Base sin migrar, para probar el migrador."""
    nombre = f"{PREFIJO_BASES}{uuid.uuid4().hex[:10]}"
    _crear_base(servidor_pg, nombre)
    try:
        yield BasePg(nombre, servidor_pg)
    finally:
        _soltar_base(servidor_pg, nombre)
