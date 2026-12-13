"""Rol `consulta` de solo lectura y cuentas que solo crea el administrador (issue #12, CA-27).

Decisión del 2026-12-12: `admin` crea usuarios, entregadores y concesiones; `entidad`
opera (importa, resuelve coincidencias, crea jornadas, asigna entregadores);
`consulta` solo lee lo de su organización (el veedor). Corre contra los dos
backends; las pruebas de PostgreSQL se saltan si no hay base.
"""

from __future__ import annotations

import uuid

import pytest
from psycopg import errors, sql

from app.modulos.identidad import contrato
from app.nucleo import datos, db
from app.nucleo.claims import Claims
from app.nucleo.datos import esquema
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.datos.protocolo import Prohibido
from app.nucleo.sesion import EnlaceNoEmitido

from .test_enlace import nuevo_comerciante

_SISTEMA = {"id", "creado_en", "anulado_en", "anulado_por", "anulado_motivo"}


@pytest.fixture(params=["json", "postgres"])
def almacen(request):
    if request.param == "json":
        nuevo = AlmacenJson()
    else:
        nuevo = AlmacenPostgres(pool=request.getfixturevalue("base_pg").pool)
    datos.reiniciar(nuevo)
    yield nuevo


@pytest.fixture
def consulta_a(personas) -> Claims:
    return Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "consulta")


def copia(semilla, tabla: str, org: str, **cambios) -> dict:
    """Una fila nueva con los valores de una de la semilla, para intentar insertarla."""
    filas = semilla[tabla]
    fila = next((f for f in filas if f.get("organizacion_id") == org), filas[0])
    return {**{k: v for k, v in fila.items() if k not in _SISTEMA}, "organizacion_id": org, **cambios}


def tablas_con_organizacion() -> list[esquema.Tabla]:
    return [t for t in esquema.TABLAS.values() if "organizacion_id" in t.por_nombre]


# ------------------------------------------------------------------- lectura

def test_el_admin_crea_un_usuario_de_consulta(almacen, personas):
    admin = personas["admin_a"]
    with almacen.sesion(admin) as s:
        fila = s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": str(uuid.uuid4()), "organizacion_id": str(admin.organizacion_id),
            "rol": "consulta", "nombre_visible": "Veedor Alcaldía (FICTICIO)",
        })
    assert fila["rol"] == "consulta"


def test_consulta_lee_lo_mismo_que_el_operador_de_su_organizacion(almacen, personas, consulta_a):
    for t in esquema.TABLAS.values():
        with almacen.sesion(personas["entidad_a"]) as s:
            operador = s.repo(t.modulo).listar(t.nombre, incluir_anuladas=True)
        with almacen.sesion(consulta_a) as s:
            veedor = s.repo(t.modulo).listar(t.nombre, incluir_anuladas=True)
        assert veedor == operador, t.nombre
        assert all(f.get("organizacion_id") in (None, str(consulta_a.organizacion_id)) for f in veedor), t.nombre


def test_consulta_no_ve_otra_organizacion(almacen, personas, ids, consulta_a):
    with almacen.sesion(consulta_a) as s:
        assert s.repo("identidad").obtener("organizacion", ids.org_b) is None
        assert s.repo("identidad").obtener("beneficiario", ids.pedro) is None


# ------------------------------------------------------------------- escritura

@pytest.mark.parametrize("tabla,modulo", [
    ("registro_ayuda", "ingesta"),   # importar
    ("jornada", "entregas"),         # crear jornada
    ("programa", "entregas"),
])
def test_consulta_no_importa_ni_crea_jornadas_y_el_operador_si(almacen, semilla, ids, personas, consulta_a, tabla, modulo):
    with pytest.raises(Prohibido):
        with almacen.sesion(consulta_a) as s:
            s.repo(modulo).insertar(tabla, copia(semilla, tabla, ids.org_a))
    with almacen.sesion(personas["entidad_a"]) as s:
        creada = s.repo(modulo).insertar(tabla, copia(semilla, tabla, ids.org_a))
    assert creada["organizacion_id"] == ids.org_a


def test_consulta_no_actualiza_ni_anula_nada(almacen, personas, consulta_a):
    for t in tablas_con_organizacion():
        with almacen.sesion(personas["entidad_a"]) as s:
            filas = s.repo(t.modulo).listar(t.nombre)
        if not filas:
            continue
        objetivo = filas[0][t.pk]
        with pytest.raises(Prohibido):
            with almacen.sesion(consulta_a) as s:
                s.repo(t.modulo).anular(t.nombre, objetivo, "prueba de solo lectura")
        with almacen.sesion(personas["entidad_a"]) as s:
            assert s.repo(t.modulo).obtener(t.nombre, objetivo)["anulado_en"] is None, t.nombre


def _usuario(org: str, rol: str) -> dict:
    return {"usuario_id": str(uuid.uuid4()), "organizacion_id": org, "rol": rol, "nombre_visible": "Nuevo (FICTICIO)"}


@pytest.mark.parametrize("quien", ["entidad_a", "consulta"])
def test_solo_el_admin_crea_usuarios_y_entregadores(almacen, personas, ids, consulta_a, quien):
    claims = consulta_a if quien == "consulta" else personas[quien]
    with pytest.raises(Prohibido):
        with almacen.sesion(claims) as s:
            s.repo("identidad").insertar("usuario_organizacion", _usuario(ids.org_a, "entregador"))
    with pytest.raises(Prohibido):
        with almacen.sesion(claims) as s:
            s.repo("identidad").insertar("entregador", {"organizacion_id": ids.org_a, "usuario_id": str(uuid.uuid4())})
    with pytest.raises(Prohibido):
        with almacen.sesion(claims) as s:
            s.repo("identidad").anular("entregador", ids.entregador, "prueba")


def test_el_admin_crea_usuarios_y_entregadores_de_su_organizacion(almacen, personas, ids):
    admin = personas["admin_a"]
    nuevo = _usuario(ids.org_a, "entregador")
    with almacen.sesion(admin) as s:
        s.repo("identidad").insertar("usuario_organizacion", nuevo)
        e = s.repo("identidad").insertar("entregador", {"organizacion_id": ids.org_a, "usuario_id": nuevo["usuario_id"]})
    assert e["organizacion_id"] == ids.org_a
    # Y no en otra organización.
    with pytest.raises(Prohibido):
        with almacen.sesion(admin) as s:
            s.repo("identidad").insertar("entregador", {"organizacion_id": ids.org_b, "usuario_id": str(uuid.uuid4())})


def test_consulta_no_emite_enlaces_de_acceso_y_el_operador_si(almacen, personas, consulta_a):
    usuario = nuevo_comerciante(personas, telefono="3990000066")
    with pytest.raises(EnlaceNoEmitido):
        with almacen.sesion(consulta_a) as s:
            contrato.emitir_enlace_de_acceso(s, usuario_id=uuid.UUID(usuario))
    with almacen.sesion(personas["entidad_a"]) as s:
        assert contrato.emitir_enlace_de_acceso(s, usuario_id=uuid.UUID(usuario)).telefono == "3990000066"


def test_consulta_deja_rastro_en_la_auditoria(almacen, personas, consulta_a):
    """La auditoría no lleva la restrictiva: lo que haga un veedor también se registra (CA-14)."""
    with almacen.sesion(consulta_a) as s:
        s.repo("identidad").auditar("consulta.prueba", "beneficiario")
    with almacen.sesion(personas["admin_a"]) as s:
        assert s.repo("auditoria").listar_auditoria()[-1]["accion"] == "consulta.prueba"


# ------------------------------------------------------------- PostgreSQL

@pytest.mark.postgres
def test_toda_tabla_de_modo_normal_tiene_la_restrictiva_de_consulta(base_pg):
    with base_pg.admin() as conn:
        normales = {r[0] for r in conn.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'traza' AND c.relkind = 'r'"
            " AND has_table_privilege('traza_aplicacion', c.oid, 'UPDATE')").fetchall()}
        politicas = conn.execute(
            "SELECT tablename, policyname, permissive, cmd FROM pg_policies"
            " WHERE schemaname = 'traza' AND policyname IN ('consulta_no_inserta', 'consulta_no_actualiza')"
        ).fetchall()
    assert {t for t, *_ in politicas} == normales and len(normales) >= 8
    assert all(p == "RESTRICTIVE" for _, _, p, _ in politicas)
    assert len(politicas) == 2 * len(normales)


@pytest.mark.postgres
def test_una_tabla_nueva_nace_con_la_restrictiva(base_pg, personas, consulta_a):
    """Como hará la tabla de coincidencias: su política permite a es_de_entidad() y aun así consulta no escribe."""
    with base_pg.admin() as conn:
        conn.execute("CREATE TABLE traza.coincidencia_prueba (id uuid PRIMARY KEY DEFAULT gen_random_uuid(),"
                     " organizacion_id uuid NOT NULL, estado text NOT NULL, creado_en timestamptz NOT NULL DEFAULT now())")
        conn.execute("SELECT traza.proteger_tabla('traza.coincidencia_prueba')")
        conn.execute("CREATE POLICY ver ON traza.coincidencia_prueba FOR SELECT TO traza_aplicacion"
                     " USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())")
        conn.execute("CREATE POLICY escribir ON traza.coincidencia_prueba FOR ALL TO traza_aplicacion"
                     " USING (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())"
                     " WITH CHECK (organizacion_id = traza.claim_organizacion() AND traza.es_de_entidad())")
    org = str(personas["entidad_a"].organizacion_id)
    with db.transaccion(personas["entidad_a"], pool=base_pg.pool) as conn:
        conn.execute("INSERT INTO traza.coincidencia_prueba (organizacion_id, estado) VALUES (%s, 'pendiente')", (org,))
    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(consulta_a, pool=base_pg.pool) as conn:
            conn.execute("INSERT INTO traza.coincidencia_prueba (organizacion_id, estado) VALUES (%s, 'x')", (org,))
    with db.transaccion(consulta_a, pool=base_pg.pool) as conn:
        assert conn.execute("SELECT count(*) AS n FROM traza.coincidencia_prueba").fetchone()["n"] == 1
        cambiadas = conn.execute("UPDATE traza.coincidencia_prueba SET estado = 'resuelta' RETURNING id").fetchall()
        assert cambiadas == [], "resolver una coincidencia: cero filas para consulta"


@pytest.mark.postgres
def test_la_base_acepta_el_rol_consulta_y_rechaza_uno_inventado(base_pg, ids):
    with base_pg.admin() as conn:
        conn.execute("INSERT INTO traza.usuario_organizacion (usuario_id, organizacion_id, rol, nombre_visible)"
                     " VALUES (gen_random_uuid(), %s, 'consulta', 'Veedor (FICTICIO)')", (ids.org_a,))
        with pytest.raises(errors.CheckViolation):
            conn.execute("INSERT INTO traza.usuario_organizacion (usuario_id, organizacion_id, rol, nombre_visible)"
                         " VALUES (gen_random_uuid(), %s, 'superveedor', 'X')", (ids.org_a,))
        assert conn.execute(sql.SQL("SELECT traza.opera_su_organizacion()")).fetchone()[0] is False
