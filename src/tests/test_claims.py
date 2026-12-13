"""Los claims se fijan en un solo punto y no cambian (issue #12, CA-6 a CA-9).

- CA-6: una transacción sin claims ve cero filas en toda tabla del dominio.
- CA-7: el rol de conexión no puede cambiar a un rol con más privilegios, desactivar
  RLS ni alterar tablas; sin asumir el rol de aplicación no lee nada.
- CA-8: dos transacciones seguidas sobre la misma conexión no heredan rol ni claims.
- CA-9: los claims de una sesión de datos son de solo lectura; si alguien los cambia
  en la base, la transacción se revierte; y fuera de `nucleo/db.py` no hay otro
  punto del código que los fije.

Las pruebas de PostgreSQL se saltan si no hay base (`make db-up`).
"""

from __future__ import annotations

import ast
import dataclasses
import io
import re
import tokenize
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import errors, sql

from app.nucleo import db
from app.nucleo.claims import SIN_CLAIMS, Claims
from app.nucleo.datos import esquema
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.migrar import _COMENTARIOS

from .conftest import SRC

RAIZ_APP = SRC / "app"
DIRS_SQL = (SRC / "db" / "migraciones", RAIZ_APP / "modulos")
UNICO_PUNTO = RAIZ_APP / "nucleo" / "db.py"


# ------------------------------------------------- CA-9: un solo punto fija los claims

_FIJAN_IDENTIDAD = tuple(
    (re.compile(patron, re.I), nombre)
    for patron, nombre in (
        (r"\bset_config\s*\(", "set_config"),
        (r"\bSET\s+(?:LOCAL\s+|SESSION\s+)?ROLE\b", "SET ROLE"),
        (r"\bRESET\s+ROLE\b", "RESET ROLE"),
        (r"\bRESET\s+ALL\b", "RESET ALL"),
        (r"\bSET\s+(?:LOCAL\s+|SESSION\s+)?\"?traza\.", "SET traza.*"),
        (r"\bRESET\s+\"?traza\.", "RESET traza.*"),
        (r"\bSESSION\s+AUTHORIZATION\b", "SESSION AUTHORIZATION"),
        (r"\bDISCARD\s+(?:ALL|PLANS|SEQUENCES|TEMP|TEMPORARY)\b", "DISCARD"),
    )
)


def _codigo_python(texto: str) -> str:
    """El código sin comentarios ni docstrings: el SQL de verdad vive en cadenas normales."""
    arbol = ast.parse(texto)
    docstrings = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            cuerpo = nodo.body
            if cuerpo and isinstance(cuerpo[0], ast.Expr) and isinstance(cuerpo[0].value, ast.Constant) \
                    and isinstance(cuerpo[0].value.value, str):
                docstrings.add((cuerpo[0].lineno, cuerpo[0].col_offset))
    piezas = []
    for tok in tokenize.generate_tokens(io.StringIO(texto).readline):
        if tok.type == tokenize.COMMENT:
            continue
        if tok.type == tokenize.STRING and tok.start in docstrings:
            continue
        piezas.append(tok.string)
    return " ".join(piezas)


def fijan_identidad(texto: str, *, es_sql: bool) -> list[str]:
    codigo = _COMENTARIOS.sub(" ", texto) if es_sql else _codigo_python(texto)
    return [nombre for patron, nombre in _FIJAN_IDENTIDAD if patron.search(codigo)]


@pytest.mark.parametrize("codigo,es_sql", [
    ("conn.execute(\"SELECT set_config('traza.rol', 'admin', true)\")", False),
    ("conn.execute('SET LOCAL ROLE traza_aplicacion')", False),
    ("conn.execute('RESET ROLE')", False),
    ("conn.execute('SET traza.organizacion_id = 1')", False),
    ("conn.execute(\"SET SESSION AUTHORIZATION 'x'\")", False),
    ("CREATE FUNCTION f() RETURNS void AS $$ SELECT set_config('traza.rol', 'admin', true) $$ LANGUAGE sql;", True),
    ("SET LOCAL ROLE traza_admin;", True),
])
def test_el_verificador_detecta_quien_fija_la_identidad(codigo, es_sql):
    assert fijan_identidad(codigo, es_sql=es_sql)


@pytest.mark.parametrize("codigo,es_sql", [
    ('"""Los claims se fijan con set_config(..., true) en db.py."""\nx = 1', False),
    ("# SET LOCAL ROLE en un comentario\nx = 1", False),
    ("x = current_setting = 'traza.rol'", False),
    ("-- SET ROLE en un comentario\nSELECT current_setting('traza.rol', true);", True),
])
def test_el_verificador_no_confunde_comentarios_ni_lecturas(codigo, es_sql):
    assert fijan_identidad(codigo, es_sql=es_sql) == []


def test_solo_nucleo_db_fija_el_rol_y_los_claims():
    """CA-9: una búsqueda en el código no encuentra otro punto que los fije."""
    hallazgos = []
    for archivo in sorted(RAIZ_APP.rglob("*.py")):
        if archivo == UNICO_PUNTO:
            continue
        encontrado = fijan_identidad(archivo.read_text(encoding="utf-8"), es_sql=False)
        if encontrado:
            hallazgos.append(f"{archivo.relative_to(SRC)}: {', '.join(encontrado)}")
    for directorio in DIRS_SQL:
        for archivo in sorted(Path(directorio).rglob("*.sql")):
            encontrado = fijan_identidad(archivo.read_text(encoding="utf-8"), es_sql=True)
            if encontrado:
                hallazgos.append(f"{archivo.relative_to(SRC)}: {', '.join(encontrado)}")
    assert hallazgos == [], "Solo nucleo/db.py fija el rol y los claims:\n" + "\n".join(hallazgos)
    # Y el punto único sí los fija: la prueba no pasa por buscar en el lugar equivocado.
    assert "set_config" in fijan_identidad(UNICO_PUNTO.read_text(encoding="utf-8"), es_sql=False)


# ------------------------------------------------ CA-9: claims de solo lectura en Python

@pytest.fixture(params=["json", "postgres"])
def almacen(request):
    if request.param == "json":
        yield AlmacenJson()
        return
    base = request.getfixturevalue("base_pg")
    yield AlmacenPostgres(pool=base.pool)


def test_los_claims_de_una_sesion_de_datos_son_de_solo_lectura(almacen, personas):
    entidad, otra = personas["entidad_a"], personas["entidad_b"]
    with almacen.sesion(entidad) as s:
        with pytest.raises(AttributeError):
            s.claims = otra
        with pytest.raises(AttributeError):
            s._claims = otra
        with pytest.raises(dataclasses.FrozenInstanceError):
            s.claims.organizacion_id = otra.organizacion_id  # type: ignore[misc]
        with pytest.raises(AttributeError):
            s.repo("identidad")._s.claims = otra
        assert s.claims == entidad
        # Lo que ve sigue siendo lo de su organización.
        orgs = {f["organizacion_id"] for f in s.repo("identidad").listar("usuario_organizacion")}
        assert orgs == {str(entidad.organizacion_id)}


def test_una_sesion_de_datos_exige_claims():
    with pytest.raises(TypeError):
        with AlmacenJson().sesion(None):  # type: ignore[arg-type]
            pass


# ------------------------------------------------------------------- CA-6

def _tablas_del_dominio() -> list[esquema.Tabla]:
    return list(esquema.TABLAS.values())


def test_sin_claims_cada_tabla_del_dominio_da_cero_filas_en_los_dos_backends(almacen):
    with almacen.sesion(SIN_CLAIMS) as s:
        for t in _tablas_del_dominio():
            if t.publica:  # catálogo público de oferta (ADR 0016): sin organización ni datos personales
                continue
            assert s.repo(t.modulo).listar(t.nombre, incluir_anuladas=True) == [], t.nombre
        assert s.repo("auditoria").listar_auditoria() == []


pytestmark_pg = pytest.mark.postgres


@pytestmark_pg
def test_sin_claims_la_transaccion_de_la_api_ve_cero_filas_en_toda_tabla(base_pg):
    with base_pg.admin() as admin:
        tablas = [r[0] for r in admin.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'traza' AND c.relkind = 'r' ORDER BY 1").fetchall()]
        con_filas = {t for t in tablas
                     if admin.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("traza", t))).fetchone()[0]}
    assert {"organizacion", "beneficiario", "usuario_organizacion"} <= con_filas, "la prueba necesita datos"
    internas = {"migracion_aplicada", "cuenta_acceso", "sesion_acceso", "enlace_acceso"}
    publicas = {t.nombre for t in esquema.TABLAS.values() if t.publica}  # catálogo de oferta (ADR 0016)
    with db.transaccion(SIN_CLAIMS, pool=base_pg.pool) as conn:
        for tabla in tablas:
            consulta = sql.SQL("SELECT count(*) AS n FROM {}").format(sql.Identifier("traza", tabla))
            if tabla in internas:
                with pytest.raises(errors.InsufficientPrivilege):
                    with conn.transaction():
                        conn.execute(consulta)
                continue
            if tabla in publicas:
                continue
            assert conn.execute(consulta).fetchone()["n"] == 0, tabla


# ------------------------------------------------------------------- CA-7

def _dueno(base_pg) -> str:
    with base_pg.admin() as admin:
        return admin.execute("SELECT current_user").fetchone()[0]


@pytestmark_pg
@pytest.mark.parametrize("como", ["conexion", "aplicacion"])
def test_la_conexion_no_puede_escalar_ni_desarmar_las_barreras(base_pg, como):
    dueno = _dueno(base_pg)
    intentos = [
        sql.SQL("SET ROLE {}").format(sql.Identifier(dueno)),
        sql.SQL("SET ROLE postgres"),
        sql.SQL("SET SESSION AUTHORIZATION {}").format(sql.Identifier(dueno)),
        sql.SQL("ALTER TABLE traza.beneficiario DISABLE ROW LEVEL SECURITY"),
        sql.SQL("ALTER TABLE traza.beneficiario NO FORCE ROW LEVEL SECURITY"),
        sql.SQL("ALTER TABLE traza.beneficiario ADD COLUMN espia text"),
        sql.SQL("ALTER TABLE traza.auditoria DISABLE TRIGGER ALL"),
        sql.SQL("DROP POLICY beneficiario_ver ON traza.beneficiario"),
        sql.SQL("CREATE POLICY abierta ON traza.beneficiario FOR SELECT USING (true)"),
        sql.SQL("ALTER ROLE traza_conexion BYPASSRLS"),
        sql.SQL("ALTER ROLE traza_aplicacion SUPERUSER"),
        sql.SQL("CREATE ROLE intruso SUPERUSER LOGIN"),
        sql.SQL("GRANT {} TO traza_conexion").format(sql.Identifier(dueno)),
        sql.SQL("CREATE TABLE traza.intrusa (x int)"),
    ]
    with base_pg.conexion() as conn:
        if como == "aplicacion":
            conn.execute("SET ROLE traza_aplicacion")
        for consulta in intentos:
            with pytest.raises((errors.InsufficientPrivilege, errors.InvalidParameterValue, errors.UndefinedObject)):
                conn.execute(consulta)
        assert conn.execute("SELECT current_user").fetchone()[0] in ("traza_conexion", "traza_aplicacion")
        if como == "aplicacion":
            # Apagar row_security no salta las políticas: con RLS forzado la consulta falla.
            conn.execute("SET row_security = off")
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute("SELECT count(*) FROM traza.beneficiario")
    with base_pg.admin() as admin:
        fila = admin.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = 'traza.beneficiario'::regclass"
        ).fetchone()
        assert fila == (True, True)
        roles = admin.execute(
            "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname IN ('traza_conexion', 'traza_aplicacion')"
        ).fetchall()
        assert all(not su and not bypass for _, su, bypass in roles)
        assert admin.execute("SELECT count(*) FROM pg_roles WHERE rolname = 'intruso'").fetchone()[0] == 0


@pytestmark_pg
def test_sin_asumir_el_rol_de_aplicacion_la_conexion_no_lee_el_dominio(base_pg):
    with base_pg.conexion() as conn:
        for t in _tablas_del_dominio():
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier("traza", t.nombre)))


# ------------------------------------------------------------------- CA-8

_IDENTIDAD = ("SELECT pg_backend_pid() AS pid, current_user::text AS rol,"
              " coalesce(current_setting('traza.usuario_id', true), '') AS u,"
              " coalesce(current_setting('traza.organizacion_id', true), '') AS o,"
              " coalesce(current_setting('traza.rol', true), '') AS r")


@pytestmark_pg
def test_dos_transacciones_seguidas_en_la_misma_conexion_no_heredan_rol_ni_claims(base_pg, personas):
    pool = db.crear_pool(base_pg.conninfo_conexion, 1, 1)
    try:
        admin = personas["admin_a"]
        with db.transaccion(admin, pool=pool) as conn:
            primera = conn.execute(_IDENTIDAD).fetchone()
        assert (primera["rol"], primera["r"], primera["o"]) == ("traza_aplicacion", "admin", str(admin.organizacion_id))
        with db.transaccion(SIN_CLAIMS, pool=pool) as conn:
            segunda = conn.execute(_IDENTIDAD).fetchone()
            assert conn.execute("SELECT count(*) AS n FROM traza.beneficiario").fetchone()["n"] == 0
        assert segunda["pid"] == primera["pid"], "es la misma conexión"
        assert (segunda["u"], segunda["o"], segunda["r"]) == ("", "", "")
        # Fuera de toda transacción la conexión vuelve a ser solo el rol de conexión.
        with pool.connection() as conn:
            fuera = conn.execute(_IDENTIDAD).fetchone()
        assert fuera["pid"] == primera["pid"] and fuera["rol"] == "traza_conexion"
        assert (fuera["u"], fuera["o"], fuera["r"]) == ("", "", "")
    finally:
        pool.close()


@pytestmark_pg
def test_una_transaccion_que_falla_tampoco_deja_rol_ni_claims(base_pg, personas):
    pool = db.crear_pool(base_pg.conninfo_conexion, 1, 1)
    try:
        with pytest.raises(RuntimeError):
            with db.transaccion(personas["admin_a"], pool=pool):
                raise RuntimeError("falla a mitad de camino")
        with db.transaccion(SIN_CLAIMS, pool=pool) as conn:
            fila = conn.execute(_IDENTIDAD).fetchone()
        assert (fila["u"], fila["o"], fila["r"]) == ("", "", "")
    finally:
        pool.close()


@pytestmark_pg
def test_un_valor_de_sesion_que_se_cuele_se_limpia_al_volver_al_pool(base_pg, personas):
    """Aunque algo fijara un claim a nivel de sesión (igual al de la transacción, para
    pasar la guarda), la conexión vuelve limpia al pool."""
    pool = db.crear_pool(base_pg.conninfo_conexion, 1, 1)
    entidad = personas["entidad_a"]
    try:
        with db.transaccion(entidad, pool=pool) as conn:
            conn.execute("SELECT set_config('traza.rol', 'entidad', false)")
        with pool.connection() as conn:
            fila = conn.execute(_IDENTIDAD).fetchone()
        assert fila["r"] == "" and fila["rol"] == "traza_conexion"
    finally:
        pool.close()


# ----------------------------------------- CA-9: cambiar los claims en la base no sirve

@pytestmark_pg
@pytest.mark.parametrize("cambio", [
    "SELECT set_config('traza.organizacion_id', %(org)s, true)",
    "SELECT set_config('traza.rol', 'admin', true)",
    "SET LOCAL ROLE traza_publico",
    "RESET ROLE",
])
def test_si_alguien_cambia_rol_o_claims_la_transaccion_se_revierte(base_pg, personas, ids, cambio):
    entidad = personas["entidad_a"]
    almacen = AlmacenPostgres(pool=base_pg.pool)
    with base_pg.admin() as admin:
        antes = admin.execute("SELECT count(*) FROM traza.auditoria").fetchone()[0]
    with pytest.raises(db.ClaimsAlterados):
        with almacen.sesion(entidad) as s:
            s.repo("identidad").auditar("prueba.antes", "prueba")
            s._c.execute(cambio, {"org": ids.org_b} if "%(" in cambio else None)  # lo que ninguna ruta puede hacer: tocar la conexión
            try:
                s.repo("identidad").auditar("prueba.despues", "prueba")
            except Exception:
                pass
    with base_pg.admin() as admin:
        despues = admin.execute("SELECT count(*) FROM traza.auditoria").fetchone()[0]
    assert despues == antes, "nada de la transacción quedó"
    # Y la sesión siguiente tiene la identidad que le corresponde, no la cambiada.
    with almacen.sesion(entidad) as s:
        orgs = {f["organizacion_id"] for f in s.repo("identidad").listar("usuario_organizacion")}
    assert orgs == {str(entidad.organizacion_id)}


@pytestmark_pg
def test_la_guarda_no_estorba_a_una_transaccion_normal(base_pg, personas):
    entidad = personas["entidad_a"]
    almacen = AlmacenPostgres(pool=base_pg.pool)
    with almacen.sesion(entidad) as s:
        s.repo("identidad").auditar("prueba.normal", "prueba")
    with almacen.sesion(Claims(uuid.uuid4(), entidad.organizacion_id, "admin")) as s:
        assert s.repo("auditoria").listar_auditoria()[-1]["accion"] == "prueba.normal"


@pytestmark_pg
def test_la_lectura_publica_tambien_esta_guardada(base_pg):
    with pytest.raises(db.ClaimsAlterados):
        with db.lectura_publica(pool=base_pg.pool) as conn:
            conn.execute("SET LOCAL ROLE traza_aplicacion")
    with pytest.raises(psycopg.Error):
        with db.lectura_publica(pool=base_pg.pool) as conn:
            conn.execute("SELECT count(*) FROM traza.organizacion")
