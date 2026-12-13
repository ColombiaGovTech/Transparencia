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
    from app.nucleo import datos, eventos, limite, simulacion

    datos.reiniciar()
    eventos.limpiar_suscripciones()
    limite.LIMITADOR.reiniciar()
    simulacion.limpiar()
    yield
    datos.reiniciar()
    eventos.limpiar_suscripciones()
    simulacion.limpiar()


@pytest.fixture(scope="session")
def semilla():
    from app.nucleo.datos.semilla import leer_semilla

    return leer_semilla()


ESPACIO = uuid.UUID("5d0f1a52-7b6e-4a07-9a53-0f6e5a1c2d11")  # el mismo de scripts/generar_datos_simulados.py


def uid(nombre: str) -> str:
    """Identificador estable de la semilla: uuid5 del nombre que le da el generador."""
    return str(uuid.uuid5(ESPACIO, nombre))


def documento(clave: str) -> str:
    """Documento ficticio (CC) de una persona de la semilla, con la numeración del generador."""
    fijos = {"juan": 1, "marta": 2, "pedro": 3}
    if clave in fijos:
        return f"{1000000000 + fijos[clave]}"
    if clave == "diego_b":
        clave = "z3-07"  # la misma persona que Diego en la Alcaldía
    orden = [f"z{z}-{k:02d}" for z, n in ((1, 11), (2, 6), (3, 11), (4, 3), (5, 2)) for k in range(1, n + 1)] + ["lucia"]
    return f"{1000000101 + orden.index(clave)}"


class Ids:
    """Identificadores de la semilla ficticia, por nombre.

    Juan, Marta y Pedro son los tres beneficiarios originales. Las demás personas se
    piden por su clave del generador: `ids.b("z3-07")` (ver docs/desarrollo/contratos.md).
    """

    def __init__(self, semilla):
        orgs = {f["nombre"].split()[0]: f["id"] for f in semilla["organizacion"]}
        self.org_a, self.org_b, self.org_ciudadana = orgs["Alcaldía"], orgs["Fundación"], orgs["Registro"]
        self.usuarios = {f["nombre_visible"]: f for f in semilla["usuario_organizacion"]}
        self.juan, self.marta, self.pedro = (uid(f"beneficiario/{c}") for c in ("juan", "marta", "pedro"))
        self.entregador = uid("entregador/a")
        # Registros ciudadanos de la semilla: ninguna entidad los ve salvo la toma de la Fundación.
        self.ciudadano1, self.ciudadano2, self.ciudadano3 = (uid(f"beneficiario/ciudadano{k}") for k in (1, 2, 3))
        self.toma_fundacion = uid("toma/fundacion/ciudadano1")
        self.entregas = {self.juan: uid("entrega/juan"), self.marta: uid("entrega/marta")}
        self.zonas = [f["codigo"] for f in semilla["zona"]]
        self.programa_a = uid("programa/a")
        self.jornada = uid("jornada/a1")
        self.negocios = {}
        for f in semilla["negocio"]:
            self.negocios.setdefault(f["beneficiario_id"], f["id"])

    @staticmethod
    def b(clave: str) -> str:
        return uid(f"beneficiario/{clave}")

    @staticmethod
    def j(clave: str) -> str:
        return uid(f"jornada/{clave}")

    @staticmethod
    def programa(clave: str) -> str:
        return uid(f"programa/{clave}")

    @staticmethod
    def entregador_de(clave: str) -> str:
        return uid(f"entregador/{clave}")

    @staticmethod
    def entrega(jornada: str, persona: str) -> str:
        return uid(f"entrega/{persona}") if jornada == "a1" else uid(f"entrega/{jornada}/{persona}")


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
        "entregador_a2": claims("entregador", ids.org_a, "Entregador Dos"),
        "entregador_a3": claims("entregador", ids.org_a, "Entregador Tres"),
        "entregador_b": claims("entregador", ids.org_b, "Entregador"),
    }


@pytest.fixture
def llaves_de_ejemplo(monkeypatch):
    """Las llaves con que se seudonimizó y cifró la semilla: así los documentos de los archivos de ejemplo coinciden."""
    monkeypatch.setenv("APPSETTINGS_PATH", str(SRC / "appsettings.example.json"))


# ------------------------------------------------------------------ PostgreSQL

# Sin valor por defecto: las pruebas no crean bases en un servidor que nadie nombró. Sin la
# variable, las de PostgreSQL se saltan con el motivo; en el CI (variable CI definida) fallan,
# para que el CI no pierda cobertura en silencio. `make test` la pasa con la base de `make db-up`.
URL_SERVIDOR = os.environ.get("TRAZA_TEST_ADMIN_URL") or None
_FIXTURES_DE_BASE = {"servidor_pg", "plantilla_pg", "base_pg", "base_vacia_pg"}
# Subconjunto crítico que corre en cada PR. La suite completa (1.600+ pruebas)
# la corren los agentes en local con `make test`; ver README.
ARCHIVOS_CI_API = frozenset({
    "test_configuracion.py",
    "test_esquema.py",
    "test_fronteras.py",
    "test_migraciones_reglas.py",
    "test_migraciones_contra_main.py",
    "test_http.py",
    "test_json_store.py",
    "test_eventos.py",
    "test_credenciales.py",
    "test_seudonimo.py",
    "test_registro_qr.py",
    "test_seguimiento.py",
    "test_telegram_documento.py",
    "test_telegram_webhook.py",
    "test_marca_postgres.py",
    "test_sesion.py",
    "test_enlace.py",
    "test_entregas_operativo_sse.py",
    "test_matriz_acceso.py",
})
ARCHIVOS_CI_DB = frozenset({
    "test_postgres.py",
    "test_claims.py",
    "test_rol_consulta.py",
    "test_politicas_registro_y_entrega.py",
    "test_identificador_qr.py",
    "test_contrato_datos.py",
    "test_enlace.py",
    "test_sesion.py",
    "test_entregas_escaneo.py",
    "test_registro_deuda.py",
    "test_entregas_jornada.py",
    "test_cruce.py",
    "test_matriz_acceso.py",
})


def usa_postgres(item: pytest.Item) -> bool:
    """La prueba toca PostgreSQL: pide una fixture de base o corre la variante "postgres" de una parametrizada.

    Algunas fixtures parametrizadas (`almacen`, `entorno`) piden `base_pg` por dentro con
    `getfixturevalue`, así que no aparece en `fixturenames`: se mira el parámetro.
    """
    if _FIXTURES_DE_BASE & set(getattr(item, "fixturenames", ())):
        return True
    callspec = getattr(item, "callspec", None)
    return callspec is not None and "postgres" in callspec.params.values()


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Toda prueba que toca PostgreSQL lleva la marca `postgres`: `-m "not postgres"` no toca ninguna base."""
    for item in items:
        if item.path.name in ARCHIVOS_CI_API:
            item.add_marker(pytest.mark.ci_api)
        if item.path.name in ARCHIVOS_CI_DB:
            item.add_marker(pytest.mark.ci_db)
        if usa_postgres(item) and item.get_closest_marker("postgres") is None:
            item.add_marker(pytest.mark.postgres)


# Dueño de los objetos al migrar (en el CI, un rol que no es superusuario). Por defecto, el mismo
# servidor de pruebas. Una sola asignación de URL_SERVIDOR: arriba, sin valor por defecto.
URL_PROPIETARIO = os.environ.get("TRAZA_TEST_OWNER_URL") or URL_SERVIDOR
CLAVE_CONEXION = os.environ.get("TRAZA_TEST_CONEXION_CLAVE", "traza_conexion_local")
PREFIJO_BASES = "traza_test_"


class BasePg:
    """Una base PostgreSQL desechable creada para una prueba."""

    def __init__(self, nombre: str, url_servidor: str) -> None:
        from psycopg.conninfo import make_conninfo

        self.nombre = nombre
        # Las migraciones usan el dueño NOSUPERUSER; las pruebas cargan datos y
        # hacen inspecciones con el superusuario del servidor de pruebas.
        self.conninfo_admin = make_conninfo(url_servidor, dbname=nombre)
        self.conninfo_propietario = make_conninfo(URL_PROPIETARIO, dbname=nombre)
        self.conninfo_conexion = make_conninfo(url_servidor, dbname=nombre, user="traza_conexion", password=CLAVE_CONEXION)

    def admin(self):
        import psycopg

        return psycopg.connect(self.conninfo_admin, autocommit=True)

    def propietario(self):
        import psycopg

        return psycopg.connect(self.conninfo_propietario, autocommit=True)

    def conexion(self):
        import psycopg

        return psycopg.connect(self.conninfo_conexion, autocommit=True)


def _crear_base(servidor: str, nombre: str, plantilla: str | None = None) -> None:
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict

    assert nombre.startswith(PREFIJO_BASES)
    with psycopg.connect(servidor, autocommit=True) as conn:
        consulta = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nombre))
        if plantilla:
            consulta += sql.SQL(" TEMPLATE {}").format(sql.Identifier(plantilla))
        conn.execute(consulta)
        # El dueño de las migraciones debe poder crear el esquema y las tablas.
        propietario = conninfo_to_dict(URL_PROPIETARIO).get("user")
        if propietario:
            conn.execute(
                sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                    sql.Identifier(nombre), sql.Identifier(propietario)
                )
            )


def _instalar_extensiones(servidor: str, nombre: str) -> None:
    """Deja pgcrypto y PostGIS en una base nueva; el dueño no es superusuario."""
    import psycopg
    from psycopg.conninfo import make_conninfo

    with psycopg.connect(make_conninfo(servidor, dbname=nombre), autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
        conn.execute("CREATE EXTENSION IF NOT EXISTS postgis")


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

    if URL_SERVIDOR is None:
        motivo = (
            "TRAZA_TEST_ADMIN_URL no está definida: las pruebas de PostgreSQL no corren. "
            "Use `make test` (base de `make db-up`) o defínala con la URL de administrador de su servidor de pruebas."
        )
        if os.environ.get("CI"):
            pytest.fail(motivo + " En el CI es obligatoria.")
        pytest.skip(motivo)
    try:
        psycopg.connect(URL_SERVIDOR, connect_timeout=3).close()
    except psycopg.OperationalError as exc:
        motivo = (
            "PostgreSQL no está disponible en la URL de TRAZA_TEST_ADMIN_URL "
            f"({exc.__class__.__name__}). Levántelo con `make db-up` y vuelva a correr."
        )
        if os.environ.get("CI"):
            pytest.fail(motivo + " En el CI la base es obligatoria.")
        pytest.skip(motivo)
    return URL_SERVIDOR


@pytest.fixture(scope="session")
def plantilla_pg(servidor_pg, semilla):
    """Base migrada y sembrada, usada como plantilla para clonar una por prueba."""
    from app.nucleo.datos.postgres_store import cargar_semilla
    from app.nucleo.migrar import migrar

    nombre = f"{PREFIJO_BASES}tpl_{uuid.uuid4().hex[:8]}"
    _crear_base(servidor_pg, nombre)
    _instalar_extensiones(servidor_pg, nombre)
    try:
        base = BasePg(nombre, servidor_pg)
        with base.propietario() as conn:
            migrar(conn, clave_conexion=CLAVE_CONEXION)
        with base.admin() as conn:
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
    _instalar_extensiones(servidor_pg, nombre)
    try:
        yield BasePg(nombre, servidor_pg)
    finally:
        _soltar_base(servidor_pg, nombre)
