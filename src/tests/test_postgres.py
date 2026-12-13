"""Pruebas de la base PostgreSQL: roles, RLS, barreras contra el borrado y migrador.

Corren contra clones desechables de una base migrada y sembrada (conftest.py). Si
no hay PostgreSQL disponible se saltan con el motivo; `make db-up` lo levanta.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timezone

import psycopg
import pytest
from psycopg import errors, sql

from app.nucleo import db, seudonimo
from app.nucleo.claims import Claims
from app.nucleo.datos import esquema
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres, cargar_semilla, sin_rls_para_semilla
from app.nucleo.datos.semilla import leer_semilla
from app.nucleo.migrar import MigracionInvalida, descubrir, estado, migrar

from .conftest import CLAVE_CONEXION, SRC

pytestmark = pytest.mark.postgres

# Tablas fuera del registro de esquema: la auditoría, la de control del migrador y
# las internas de acceso (identidad, migración 0002), que la aplicación no lee ni
# escribe: solo las opera por funciones del dueño.
SIN_PERMISOS_DE_LA_APLICACION = {"migracion_aplicada", "cuenta_acceso", "sesion_acceso", "enlace_acceso"}
FUERA_DEL_REGISTRO = {"auditoria"} | SIN_PERMISOS_DE_LA_APLICACION
FUNCIONES_DEL_DUENO = {
    "encadenar_auditoria", "verificar_cadena_auditoria",
    "es_registro_ciudadano", "organizacion_ciudadana", "es_beneficiario_ciudadano", "acceso_tomar_membresia",
    "acceso_buscar_cuenta", "acceso_registrar_fallo", "acceso_resolver_sesion",
    "acceso_abrir_sesion", "acceso_cerrar_sesion",
    "acceso_emitir_enlace", "acceso_consumir_enlace", "acceso_sesion_sin_clave", "acceso_crear_clave",
    "resolver_qr", "anular_qr_del_beneficiario",
    "acceso_tomar_membresia",
    "es_registro_ciudadano", "organizacion_ciudadana", "es_beneficiario_ciudadano",
    "tiene_concesion", "organizaciones_receptoras",
    "organizaciones_para_simulacion", "solicitud_por_numero_y_telefono",
    "beneficiario_ciudadano_por_documento",
}


def tablas_del_esquema(conn) -> list[str]:
    return [
        r[0] for r in conn.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'traza' AND c.relkind = 'r' ORDER BY 1"
        ).fetchall()
    ]


def ident(tabla: str) -> sql.Identifier:
    return sql.Identifier("traza", tabla)


# ------------------------------------------------------------------ los roles

def test_los_roles_no_tienen_atributos_peligrosos(base_pg):
    with base_pg.admin() as conn:
        filas = conn.execute(
            "SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolcanlogin, rolinherit"
            " FROM pg_roles WHERE rolname LIKE 'traza\\_%' ORDER BY 1"
        ).fetchall()
    roles = {f[0]: f[1:] for f in filas if f[0] in ("traza_conexion", "traza_aplicacion", "traza_publico")}
    # (super, bypassrls, createrole, createdb, login, inherit)
    assert roles["traza_conexion"] == (False, False, False, False, True, False)
    assert roles["traza_aplicacion"][:5] == (False, False, False, False, False)
    assert roles["traza_publico"][:5] == (False, False, False, False, False)


def test_el_rol_de_conexion_sin_set_role_no_lee_nada(base_pg):
    with base_pg.conexion() as conn:
        with base_pg.admin() as admin:
            tablas = tablas_del_esquema(admin)
        assert len(tablas) >= len(esquema.TABLAS) + 2  # las del registro, auditoria y la de control
        for tabla in tablas:
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(sql.SQL("SELECT * FROM {}").format(ident(tabla)))
        conn.execute("RESET ROLE")  # soltar el rol no le da acceso: nunca tuvo
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("SELECT count(*) FROM traza.organizacion")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("INSERT INTO traza.organizacion (nombre, tipo) VALUES ('x', 'alcaldia')")


def test_con_set_role_pero_sin_claims_no_se_ve_ninguna_fila(base_pg):
    with base_pg.conexion() as conn, base_pg.admin() as admin:
        conn.execute("SET ROLE traza_aplicacion")
        for tabla in tablas_del_esquema(admin):
            if tabla in SIN_PERMISOS_DE_LA_APLICACION:
                with pytest.raises(errors.InsufficientPrivilege):
                    conn.execute(sql.SQL("SELECT count(*) FROM {}").format(ident(tabla)))
                continue
            if esquema.TABLAS.get(tabla) is not None and esquema.TABLAS[tabla].publica:
                continue  # catálogo público de oferta (ADR 0016): sin organización ni datos personales
            assert conn.execute(sql.SQL("SELECT count(*) FROM {}").format(ident(tabla))).fetchone()[0] == 0, tabla


def test_las_organizaciones_para_simulacion_devuelven_solo_ids(base_pg, ids):
    almacen = AlmacenPostgres(pool=base_pg.pool)
    # Todas las organizaciones vigentes de la semilla: las tres originales y las secretarías
    # ficticias de Pereira y Manizales que trajo el observatorio de tres ciudades (#133).
    vigentes = sorted(str(f["id"]) for f in leer_semilla()["organizacion"] if not f.get("anulado_en"))
    assert {ids.org_a, ids.org_b, ids.org_ciudadana} <= set(vigentes)
    assert almacen.ids_de_organizaciones() == vigentes


def test_la_semilla_carga_con_un_dueno_sin_bypassrls_y_restaura_force(base_pg):
    with base_pg.propietario() as conn:
        puede = conn.execute(
            "SELECT (rolsuper OR rolbypassrls) FROM pg_roles WHERE rolname = current_user"
        ).fetchone()[0]
        if puede:
            pytest.skip("El dueño del servidor de pruebas salta RLS; la prueba corre en el CI con traza_admin_ci.")
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO traza.organizacion (id, nombre, tipo) VALUES (%s, 'Sin RLS', 'veedor')",
                (uuid.uuid4(),),
            )
        with sin_rls_para_semilla(conn):
            conn.execute(
                "INSERT INTO traza.organizacion (id, nombre, tipo) VALUES (%s, 'Con semilla', 'veedor')",
                (uuid.uuid4(),),
            )
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO traza.organizacion (id, nombre, tipo) VALUES (%s, 'Otra', 'veedor')",
                (uuid.uuid4(),),
            )
        forzada = conn.execute(
            "SELECT relforcerowsecurity FROM pg_class WHERE oid = 'traza.organizacion'::regclass"
        ).fetchone()[0]
        assert forzada is True


def test_el_rol_publico_no_lee_ninguna_tabla_ni_con_claims(base_pg, ids):
    with base_pg.conexion() as conn, base_pg.admin() as admin:
        conn.execute("SET ROLE traza_publico")
        conn.execute("SELECT set_config('traza.organizacion_id', %s, false), set_config('traza.rol', 'admin', false)", (ids.org_a,))
        for tabla in tablas_del_esquema(admin):
            with pytest.raises(errors.InsufficientPrivilege):
                conn.execute(sql.SQL("SELECT * FROM {}").format(ident(tabla)))


def test_los_claims_valen_solo_hasta_cerrar_la_transaccion(base_pg, personas):
    with db.transaccion(personas["entidad_a"], pool=base_pg.pool) as conn:
        assert conn.execute("SELECT current_user AS u, traza.claim_rol() AS r").fetchone() == {"u": "traza_aplicacion", "r": "entidad"}
    with base_pg.pool.connection() as conn:
        despues = conn.execute("SELECT current_user AS u, current_setting('traza.rol', true) AS r").fetchone()
    assert despues["u"] == "traza_conexion" and despues["r"] in (None, ""), "ni el rol ni los claims sobreviven a la transacción"


# ----------------------------------------------- invariantes de toda tabla (también las futuras)

def test_toda_tabla_tiene_rls_forzado_triggers_anti_borrado_y_permisos_minimos(base_pg):
    with base_pg.admin() as conn:
        filas = conn.execute(
            """
            SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
                   has_table_privilege('traza_aplicacion', c.oid, 'DELETE'),
                   has_table_privilege('traza_aplicacion', c.oid, 'TRUNCATE'),
                   has_table_privilege('traza_aplicacion', c.oid, 'REFERENCES'),
                   has_table_privilege('traza_aplicacion', c.oid, 'TRIGGER'),
                   has_table_privilege('traza_publico', c.oid, 'SELECT'),
                   has_table_privilege('traza_publico', c.oid, 'INSERT'),
                   has_table_privilege('traza_publico', c.oid, 'UPDATE'),
                   has_table_privilege('traza_conexion', c.oid, 'SELECT'),
                   (SELECT count(*) FROM pg_trigger t WHERE t.tgrelid = c.oid AND t.tgname = 'trg_no_delete' AND t.tgenabled = 'O'),
                   (SELECT count(*) FROM pg_trigger t WHERE t.tgrelid = c.oid AND t.tgname = 'trg_no_truncate' AND t.tgenabled = 'O'),
                   (SELECT count(*) FROM pg_attribute a WHERE a.attrelid = c.oid AND a.attname = 'anulado_en' AND NOT a.attisdropped),
                   (SELECT count(*) FROM pg_trigger t WHERE t.tgrelid = c.oid AND t.tgname = 'trg_anulados_inmutables' AND t.tgenabled = 'O')
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'traza' AND c.relkind = 'r' ORDER BY 1
            """
        ).fetchall()
    assert len(filas) >= len(esquema.TABLAS) + 2
    for (nombre, rls, forzado, borra, trunca, refs, trig, p_sel, p_ins, p_upd, c_sel, t_del, t_trunc, con_anulacion, t_anul) in filas:
        assert (rls, forzado) == (True, True), f"{nombre}: RLS debe estar habilitado y forzado"
        assert (t_del, t_trunc) == (1, 1), f"{nombre}: faltan los triggers anti-borrado"
        assert not (borra or trunca or refs or trig), f"{nombre}: la aplicación no debe poder borrar ni truncar"
        assert not (p_sel or p_ins or p_upd), f"{nombre}: el rol público no tiene permisos sobre las tablas del núcleo"
        assert not c_sel, f"{nombre}: el rol de conexión no tiene permisos por sí mismo"
        assert t_anul == (1 if con_anulacion else 0) or nombre == "auditoria", f"{nombre}: anulados sin congelar"


def test_las_funciones_con_privilegios_del_dueno_estan_endurecidas(base_pg):
    with base_pg.admin() as conn:
        definer = conn.execute(
            "SELECT p.proname, p.proconfig, has_function_privilege('traza_publico', p.oid, 'EXECUTE'),"
            " has_function_privilege('traza_conexion', p.oid, 'EXECUTE'), pg_get_userbyid(p.proowner)"
            " FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
            " WHERE n.nspname = 'traza' AND p.prosecdef"
        ).fetchall()
        proteger = conn.execute(
            "SELECT has_function_privilege('traza_aplicacion', 'traza.proteger_tabla(regclass, text)', 'EXECUTE'),"
            " has_function_privilege('traza_publico', 'traza.proteger_tabla(regclass, text)', 'EXECUTE')"
        ).fetchone()
        hay_funciones = conn.execute(
            "SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'traza_funciones')"
        ).fetchone()[0]
    assert {f[0] for f in definer} == FUNCIONES_DEL_DUENO
    for nombre, config, publico, _conexion, dueno in definer:
        busqueda = next(c for c in config if c.startswith("search_path="))
        assert busqueda.endswith("pg_temp"), f"{nombre}: pg_temp debe ir al final del search_path"
        assert publico is False, f"{nombre}: PUBLIC no ejecuta funciones del dueño"
        if hay_funciones:
            assert dueno == "traza_funciones", f"{nombre}: debe ser propiedad de traza_funciones"
    assert proteger == (False, False)


@pytest.mark.parametrize("mecanismo", ["aplicacion", "administrador"])
def test_delete_y_truncate_fallan_en_toda_tabla(base_pg, personas, ids, mecanismo):
    # Una fila de auditoría para que el DELETE por fila tenga algo que borrar.
    with db.transaccion(personas["admin_a"], pool=base_pg.pool) as conn:
        conn.execute("INSERT INTO traza.auditoria (accion, entidad) VALUES ('prueba', 'prueba')")
    with base_pg.admin() as admin:
        # Y una cuenta con su sesión, para las tablas internas de acceso.
        cuenta = admin.execute(
            "INSERT INTO traza.cuenta_acceso (usuario_id, tipo, indice_ciego, version_indice, hash_clave)"
            " VALUES (%s, 'correo', %s, 1, 'scrypt$v1$prueba') RETURNING id",
            (str(personas["admin_a"].usuario_id), b"\x01" * 32),
        ).fetchone()[0]
        admin.execute(
            "INSERT INTO traza.sesion_acceso (cuenta_id, token_hmac, version_llave, vence_en)"
            " VALUES (%s, %s, 1, now() + interval '1 hour')", (cuenta, b"\x02" * 32),
        )
        admin.execute(
            "INSERT INTO traza.enlace_acceso (usuario_id, organizacion_id, indice_ciego, version_indice,"
            " token_hmac, version_llave, creado_por, vence_en)"
            " VALUES (%s, %s, %s, 1, %s, 1, %s, now() + interval '1 hour')",
            (str(personas["admin_a"].usuario_id), str(personas["admin_a"].organizacion_id), b"\x03" * 32,
             b"\x04" * 32, str(personas["admin_a"].usuario_id)),
        )
        # La semilla no concede nada: una concesión para la tabla de concesiones.
        admin.execute(
            "INSERT INTO traza.concesion (organizacion_id, organizacion_receptora_id, alcance, creado_por, vence_en)"
            " VALUES (%s, %s, 'datos_personales_padron', %s, now() + interval '30 days')",
            (ids.org_a, ids.org_b, str(personas["admin_a"].usuario_id)),
        )
        tablas = tablas_del_esquema(admin)
        antes = {t: admin.execute(sql.SQL("SELECT count(*) FROM {}").format(ident(t))).fetchone()[0] for t in tablas}
        assert all(n > 0 for n in antes.values()), antes

        if mecanismo == "administrador":
            esperado, ejecutar = errors.RestrictViolation, admin
        else:
            conn = base_pg.conexion()
            conn.execute("SET ROLE traza_aplicacion")
            esperado, ejecutar = errors.InsufficientPrivilege, conn
        for tabla in tablas:
            with pytest.raises(esperado):
                ejecutar.execute(sql.SQL("DELETE FROM {}").format(ident(tabla)))
            # CASCADE para que PostgreSQL llegue al trigger también en las tablas referenciadas.
            with pytest.raises(esperado):
                ejecutar.execute(sql.SQL("TRUNCATE {} CASCADE").format(ident(tabla)))
        despues = {t: admin.execute(sql.SQL("SELECT count(*) FROM {}").format(ident(t))).fetchone()[0] for t in tablas}
    assert despues == antes, "ninguna fila se perdió"


# -------------------------------------------------------------------- auditoría

def test_la_auditoria_solo_admite_inserciones(base_pg, personas):
    with db.transaccion(personas["admin_a"], pool=base_pg.pool) as conn:
        conn.execute("INSERT INTO traza.auditoria (accion, entidad) VALUES ('prueba', 'prueba')")
    with base_pg.admin() as admin:
        with pytest.raises(errors.RestrictViolation):
            admin.execute("UPDATE traza.auditoria SET accion = 'otra'")
        with pytest.raises(errors.RestrictViolation):
            admin.execute("DELETE FROM traza.auditoria")
    with db.transaccion(personas["admin_a"], pool=base_pg.pool) as conn:
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("UPDATE traza.auditoria SET accion = 'otra'")


def _hash_en_python(anterior: bytes | None, fila: dict) -> bytes:
    """Calcula el hash de la cadena con la biblioteca estándar, sin reutilizar el SQL."""
    ocurrido = fila["ocurrido_en"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    cuerpo = "|".join([
        "traza/auditoria/v1", str(fila["id"]), ocurrido,
        str(fila["usuario_id"] or ""), str(fila["organizacion_id"] or ""), fila["rol"] or "",
        fila["accion"], fila["entidad"], fila["entidad_id"] or "", "{}",
    ])
    return hashlib.sha256((anterior or b"") + cuerpo.encode()).digest()


def test_el_hash_de_la_cadena_lo_calcula_la_base_y_el_cliente_no_lo_puede_falsear(base_pg, personas):
    admin = personas["admin_a"]
    with db.transaccion(admin, pool=base_pg.pool) as conn:
        # El cliente intenta fijar número, hora, autor y hash: la base los descarta.
        for i in range(3):
            conn.execute(
                "INSERT INTO traza.auditoria (id, ocurrido_en, usuario_id, organizacion_id, rol, accion, entidad,"
                " hash_anterior, hash) VALUES (999, '2000-01-01', %s, %s, 'admin', %s, 'tabla', '\\x00', '\\x01')",
                (uuid.uuid4(), uuid.uuid4(), f"accion{i}"),
            )
    with db.transaccion(admin, pool=base_pg.pool) as conn:
        filas = conn.execute("SELECT * FROM traza.auditoria ORDER BY id").fetchall()
    assert [f["id"] for f in filas] == [1, 2, 3]
    anterior = None
    for f in filas:
        assert f["ocurrido_en"].year >= 2026
        assert (f["usuario_id"], f["organizacion_id"], f["rol"]) == (admin.usuario_id, admin.organizacion_id, "admin")
        assert f["hash_anterior"] == anterior
        assert bytes(f["hash"]) == _hash_en_python(anterior, f), "el hash coincide con el cálculo independiente"
        anterior = bytes(f["hash"])
    with base_pg.admin() as conn:
        assert conn.execute("SELECT traza.verificar_cadena_auditoria()").fetchone()[0] is None


def test_la_cadena_resiste_inserciones_concurrentes(base_pg, personas):
    def insertar(n: int) -> None:
        for i in range(5):
            with db.transaccion(personas["admin_a"], pool=base_pg.pool) as conn:
                conn.execute("INSERT INTO traza.auditoria (accion, entidad) VALUES (%s, 'concurrencia')", (f"h{n}-{i}",))

    with ThreadPoolExecutor(max_workers=6) as pool:
        for futuro in [pool.submit(insertar, n) for n in range(6)]:
            futuro.result()
    with base_pg.admin() as conn:
        assert conn.execute("SELECT count(*), min(id), max(id) FROM traza.auditoria").fetchone() == (30, 1, 30)
        assert conn.execute("SELECT traza.verificar_cadena_auditoria()").fetchone()[0] is None


# ------------------------------------------------- el esquema Python = el SQL

_TIPOS_SQL = {
    "uuid": "uuid", "text": "text", "smallint": "smallint", "integer": "integer", "bigint": "bigint",
    "double": "double precision", "date": "date", "timestamptz": "timestamp with time zone",
    "bytea": "bytea", "punto": "USER-DEFINED", "poligono": "USER-DEFINED",
}


def test_el_registro_de_esquema_coincide_con_las_columnas_de_la_base(base_pg):
    with base_pg.admin() as conn:
        assert set(tablas_del_esquema(conn)) == set(esquema.TABLAS) | FUERA_DEL_REGISTRO
        for t in esquema.TABLAS.values():
            reales = conn.execute(
                "SELECT column_name, data_type, is_nullable FROM information_schema.columns"
                " WHERE table_schema = 'traza' AND table_name = %s ORDER BY ordinal_position", (t.nombre,),
            ).fetchall()
            assert [r[0] for r in reales] == list(t.nombres), f"{t.nombre}: las columnas (y su orden) deben ser las del JSON"
            for (nombre, tipo, nulable), col in zip(reales, t.columnas):
                assert tipo == _TIPOS_SQL[col.tipo], f"{t.nombre}.{nombre}"
                assert (nulable == "NO") == col.obligatoria, f"{t.nombre}.{nombre}: obligatoriedad"
            geometrias = dict(conn.execute(
                "SELECT f_geometry_column, type || ':' || srid FROM geometry_columns WHERE f_table_schema = 'traza' AND f_table_name = %s",
                (t.nombre,),
            ).fetchall())
            for col in t.columnas:
                if col.tipo in ("punto", "poligono"):
                    assert geometrias[col.nombre] == ("POINT:4326" if col.tipo == "punto" else "POLYGON:4326")
            for pk in conn.execute(
                "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey)"
                " WHERE i.indrelid = %s::regclass AND i.indisprimary", (f"traza.{t.nombre}",),
            ).fetchall():
                assert pk[0] == t.pk
            for col in t.columnas:
                if col.referencia:
                    destino = conn.execute(
                        "SELECT confrelid::regclass::text FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'f'"
                        " AND conkey = ARRAY[(SELECT attnum FROM pg_attribute WHERE attrelid = %s::regclass AND attname = %s)]",
                        (f"traza.{t.nombre}", f"traza.{t.nombre}", col.nombre),
                    ).fetchone()
                    assert destino and destino[0] == f"traza.{col.referencia}", f"{t.nombre}.{col.nombre}"


def test_las_enumeraciones_del_registro_son_las_de_los_check_de_la_base(base_pg):
    with base_pg.admin() as conn:
        for t in esquema.TABLAS.values():
            for col in t.columnas:
                if not col.valores:
                    continue
                definiciones = [
                    r[0] for r in conn.execute(
                        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'c'",
                        (f"traza.{t.nombre}",),
                    ).fetchall()
                ]
                relevantes = [d for d in definiciones if col.nombre in d and "ARRAY" in d]
                assert relevantes, f"{t.nombre}.{col.nombre}: sin CHECK de enumeración"
                assert set(re.findall(r"'([^']+)'::text", relevantes[0])) == set(col.valores), f"{t.nombre}.{col.nombre}"


def test_cada_tabla_tiene_su_politica_de_lectura_para_la_aplicacion_y_ninguna_para_el_publico(base_pg):
    with base_pg.admin() as conn:
        filas = conn.execute(
            "SELECT tablename, cmd, roles::text FROM pg_policies WHERE schemaname = 'traza'"
        ).fetchall()
    por_tabla: dict[str, set[str]] = {}
    for tabla, cmd, roles in filas:
        assert "traza_publico" not in roles and "public" not in roles.lower().replace("traza_", "")
        por_tabla.setdefault(tabla, set()).add(cmd)
    for nombre in esquema.TABLAS:
        assert "SELECT" in por_tabla[nombre], nombre


# ------------------------------------------- el registro ciudadano y su toma, en la base

def test_en_la_base_una_entidad_no_lee_un_registro_ciudadano_que_no_tomo(base_pg, personas, ids):
    # El beneficiario del registro ciudadano que la Fundación tomó: ella lo lee, ninguna otra persona.
    esperado = {"entidad_b": 1, "entidad_a": 0, "admin_a": 0, "comerciante_a": 0, "entregador_a": 0}
    for persona, n in esperado.items():
        with db.transaccion(personas[persona], pool=base_pg.pool) as conn:
            vistos = conn.execute("SELECT contacto_cifrado FROM traza.beneficiario WHERE id = %s", (ids.ciudadano1,)).fetchall()
            negocios = conn.execute("SELECT nombre FROM traza.negocio WHERE beneficiario_id = %s", (ids.ciudadano1,)).fetchall()
            assert (len(vistos), len(negocios)) == (n, n), persona
    # Los que nadie tomó, ni la Fundación ni la Alcaldía.
    for persona in ("entidad_a", "entidad_b"):
        with db.transaccion(personas[persona], pool=base_pg.pool) as conn:
            assert conn.execute(
                "SELECT count(*) AS n FROM traza.beneficiario WHERE id = ANY(%s)", ([ids.ciudadano2, ids.ciudadano3],)
            ).fetchone()["n"] == 0, persona
            assert conn.execute(
                "SELECT count(*) AS n FROM traza.negocio WHERE beneficiario_id = ANY(%s)", ([ids.ciudadano2, ids.ciudadano3],)
            ).fetchone()["n"] == 0, persona


class _Deshacer(Exception):
    """Para ver un efecto dentro de una transacción y revertirla."""


def test_en_la_base_anular_la_toma_quita_la_vista_y_no_borra_nada(base_pg, personas, ids):
    b = personas["entidad_b"]
    with pytest.raises(_Deshacer):
        with db.transaccion(b, pool=base_pg.pool) as conn:
            anuladas = conn.execute(
                "UPDATE traza.toma_registro SET anulado_en = now(), anulado_por = %s, anulado_motivo = 'ya no hace falta'"
                " WHERE id = %s", (str(b.usuario_id), ids.toma_fundacion)).rowcount
            assert anuladas == 1
            assert conn.execute("SELECT count(*) AS n FROM traza.beneficiario WHERE id = %s", (ids.ciudadano1,)).fetchone()["n"] == 0
            assert conn.execute("SELECT count(*) AS n FROM traza.negocio WHERE beneficiario_id = %s", (ids.ciudadano1,)).fetchone()["n"] == 0
            assert conn.execute("SELECT count(*) AS n FROM traza.toma_registro WHERE id = %s", (ids.toma_fundacion,)).fetchone()["n"] == 1
            raise _Deshacer
    with base_pg.admin() as admin:
        assert admin.execute("SELECT anulado_en FROM traza.toma_registro WHERE id = %s", (ids.toma_fundacion,)).fetchone()[0] is None


@pytest.mark.parametrize("ataque", [
    "cambiar el motivo",
    "pasar la toma a otro registro",
    "cambiar quién la hizo",
    "anular a nombre de otra persona",
    "tomar a nombre de otra entidad",
    "tomar a nombre de otra persona",
    "tomar un registro del padrón propio",
    "tomar un registro que no existe",
    "tomar sin ser entidad",
    "borrar la toma",
])
def test_en_la_base_las_tomas_no_se_falsean_ni_se_editan(base_pg, personas, ids, ataque):
    a, b, comerciante = personas["entidad_a"], personas["entidad_b"], personas["comerciante_a"]
    otro = str(uuid.uuid4())
    insertar = (
        "INSERT INTO traza.toma_registro (organizacion_id, beneficiario_id, tomado_por, motivo)"
        " VALUES (%s, %s, %s, 'intento (FICTICIO)')"
    )
    por_ataque = {
        "cambiar el motivo": (b, "UPDATE traza.toma_registro SET motivo = 'otro' WHERE id = %s", (ids.toma_fundacion,)),
        "pasar la toma a otro registro": (b, "UPDATE traza.toma_registro SET beneficiario_id = %s WHERE id = %s", (ids.ciudadano2, ids.toma_fundacion)),
        "cambiar quién la hizo": (b, "UPDATE traza.toma_registro SET tomado_por = %s WHERE id = %s", (otro, ids.toma_fundacion)),
        "anular a nombre de otra persona": (
            b, "UPDATE traza.toma_registro SET anulado_en = now(), anulado_por = %s, anulado_motivo = 'x' WHERE id = %s",
            (otro, ids.toma_fundacion)),
        "tomar a nombre de otra entidad": (a, insertar, (ids.org_b, ids.ciudadano2, str(a.usuario_id))),
        "tomar a nombre de otra persona": (a, insertar, (ids.org_a, ids.ciudadano2, otro)),
        "tomar un registro del padrón propio": (a, insertar, (ids.org_a, ids.juan, str(a.usuario_id))),
        "tomar un registro que no existe": (a, insertar, (ids.org_a, otro, str(a.usuario_id))),
        "tomar sin ser entidad": (comerciante, insertar, (ids.org_a, ids.ciudadano2, str(comerciante.usuario_id))),
        "borrar la toma": (b, "DELETE FROM traza.toma_registro WHERE id = %s", (ids.toma_fundacion,)),
    }
    claims, consulta, parametros = por_ataque[ataque]
    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(claims, pool=base_pg.pool) as conn:
            conn.execute(consulta, parametros)
    with base_pg.admin() as admin:  # la toma quedó como estaba
        fila = admin.execute(
            "SELECT organizacion_id::text, beneficiario_id::text, tomado_por::text, motivo, anulado_en"
            " FROM traza.toma_registro WHERE id = %s", (ids.toma_fundacion,)).fetchone()
    assert fila[0] == ids.org_b and fila[1] == ids.ciudadano1 and fila[3].startswith("Figura") and fila[4] is None


def test_en_la_base_una_entidad_ajena_no_anula_ni_ve_la_toma_de_otra(base_pg, personas, ids):
    a = personas["entidad_a"]
    with db.transaccion(a, pool=base_pg.pool) as conn:
        assert conn.execute("SELECT count(*) AS n FROM traza.toma_registro").fetchone()["n"] == 0
        anuladas = conn.execute(
            "UPDATE traza.toma_registro SET anulado_en = now(), anulado_por = %s, anulado_motivo = 'x' WHERE id = %s",
            (str(a.usuario_id), ids.toma_fundacion)).rowcount
    assert anuladas == 0
    with base_pg.admin() as admin:
        assert admin.execute("SELECT anulado_en FROM traza.toma_registro WHERE id = %s", (ids.toma_fundacion,)).fetchone()[0] is None


# -------------------------------------------------------------- la semilla en la base

def test_la_semilla_se_carga_igual_que_los_json_y_la_carga_es_idempotente(base_pg, semilla):
    with base_pg.admin() as conn:
        for nombre, filas in semilla.items():
            assert conn.execute(sql.SQL("SELECT count(*) FROM {}").format(ident(nombre))).fetchone()[0] == len(filas), nombre
        assert set(cargar_semilla(conn, semilla).values()) == {0}, "segunda carga: nada nuevo"
        assert conn.execute("SELECT count(*) FROM traza.beneficiario").fetchone()[0] == len(semilla["beneficiario"])


def test_los_dos_backends_devuelven_exactamente_lo_mismo(base_pg, personas):
    json_ = AlmacenJson()
    pg = AlmacenPostgres(base_pg.pool)
    for persona, claims in list(personas.items()) + [("sin_claims", Claims())]:
        for tabla in esquema.TABLAS:
            modulo = esquema.PROPIETARIO[tabla]
            with json_.sesion(claims) as a, pg.sesion(claims) as b:
                for anuladas in (False, True):
                    filas_a = a.repo(modulo).listar(tabla, incluir_anuladas=anuladas)
                    filas_b = b.repo(modulo).listar(tabla, incluir_anuladas=anuladas)
                    assert filas_a == filas_b, f"{persona}/{tabla}"
                for fila in filas_a:
                    pk = fila[esquema.TABLAS[tabla].pk]
                    assert a.repo(modulo).obtener(tabla, pk) == b.repo(modulo).obtener(tabla, pk)


def test_el_cifrado_no_se_puede_mover_de_una_fila_a_otra_en_la_base(base_pg, semilla, monkeypatch):
    monkeypatch.setenv("APPSETTINGS_PATH", str(SRC / "appsettings.example.json"))  # con ellas se cifró la semilla
    with base_pg.admin() as conn:
        filas = conn.execute(
            "SELECT id, contacto_cifrado FROM traza.beneficiario WHERE contacto_cifrado IS NOT NULL ORDER BY id"
        ).fetchall()
        assert len(filas) == sum(1 for f in semilla["beneficiario"] if f["contacto_cifrado"])
        for (id_fila, blob) in filas:
            assert json.loads(seudonimo.descifrar_campo(blob, tabla="beneficiario", campo="contacto_cifrado", id_fila=id_fila))["telefono"]
        (_, blob_a), (id_b, _blob_b) = filas[0], filas[1]
        # Un atacante con acceso a la base copia el contacto de una fila a otra.
        conn.execute("UPDATE traza.beneficiario SET contacto_cifrado = %s WHERE id = %s", (blob_a, id_b))
        copiado = conn.execute("SELECT contacto_cifrado FROM traza.beneficiario WHERE id = %s", (id_b,)).fetchone()[0]
    assert bytes(copiado) == bytes(blob_a)
    with pytest.raises(seudonimo.CifradoInvalido):
        seudonimo.descifrar_campo(copiado, tabla="beneficiario", campo="contacto_cifrado", id_fila=id_b)


# ------------------------------------------------------------------ el migrador

def test_el_migrador_aplica_todo_una_sola_vez_y_fija_la_clave_del_rol(base_vacia_pg):
    todas = [m.clave for m in descubrir()]
    with base_vacia_pg.propietario() as conn:
        assert migrar(conn, clave_conexion=CLAVE_CONEXION) == todas
        assert migrar(conn) == [], "la segunda vez no aplica nada"
        assert all(situacion == "aplicada" for _, situacion in estado(conn))
        registradas = conn.execute("SELECT origen || '/' || nombre FROM traza.migracion_aplicada ORDER BY aplicada_en, nombre").fetchall()
        assert {r[0] for r in registradas} == set(todas)
    with base_vacia_pg.conexion() as conn:
        assert conn.execute("SELECT current_user").fetchone()[0] == "traza_conexion"
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(base_vacia_pg.conninfo_conexion.replace(CLAVE_CONEXION, "clave_equivocada"))


def _escribir(directorio, nombre: str, texto: str):
    directorio.mkdir(parents=True, exist_ok=True)
    (directorio / nombre).write_text(texto, encoding="utf-8")


def _migrar_en(conn, tmp_path, modulos=("identidad", "registro")):
    return migrar(conn, dir_base=tmp_path / "base", dir_modulos=tmp_path / "modulos", modulos=modulos)


def test_las_migraciones_se_aplican_en_orden_nucleo_y_luego_cada_modulo(base_vacia_pg, tmp_path):
    _escribir(tmp_path / "base", "0001_a.sql", "CREATE TABLE traza.a (id int PRIMARY KEY);")
    _escribir(tmp_path / "modulos" / "identidad" / "migraciones", "0001_b.sql", "CREATE TABLE traza.b (a int REFERENCES traza.a (id));")
    _escribir(tmp_path / "modulos" / "registro" / "migraciones", "0001_c.sql", "CREATE TABLE traza.c (b int);")
    with base_vacia_pg.propietario() as conn:
        assert _migrar_en(conn, tmp_path) == ["nucleo/0001_a.sql", "identidad/0001_b.sql", "registro/0001_c.sql"]


def test_una_migracion_ya_aplicada_no_se_puede_modificar(base_vacia_pg, tmp_path):
    _escribir(tmp_path / "base", "0001_a.sql", "CREATE TABLE traza.a (id int);")
    with base_vacia_pg.propietario() as conn:
        _migrar_en(conn, tmp_path)
        _escribir(tmp_path / "base", "0001_a.sql", "CREATE TABLE traza.a (id int, extra text);")
        with pytest.raises(MigracionInvalida, match="cambió"):
            _migrar_en(conn, tmp_path)


def test_solo_avanza_una_migracion_con_numero_anterior_a_una_aplicada_se_rechaza(base_vacia_pg, tmp_path):
    _escribir(tmp_path / "base", "0002_b.sql", "CREATE TABLE traza.b (id int);")
    with base_vacia_pg.propietario() as conn:
        _migrar_en(conn, tmp_path)
        _escribir(tmp_path / "base", "0001_a.sql", "CREATE TABLE traza.a (id int);")
        with pytest.raises(MigracionInvalida, match="Numérela después"):
            _migrar_en(conn, tmp_path)


def test_un_archivo_aplicado_que_desaparece_se_detecta(base_vacia_pg, tmp_path):
    _escribir(tmp_path / "base", "0001_a.sql", "CREATE TABLE traza.a (id int);")
    with base_vacia_pg.propietario() as conn:
        _migrar_en(conn, tmp_path)
        (tmp_path / "base" / "0001_a.sql").rename(tmp_path / "base" / "0001_a.sql.bak")
        with pytest.raises(MigracionInvalida, match="no existe"):
            _migrar_en(conn, tmp_path)


def test_una_migracion_que_falla_no_queda_aplicada_ni_registrada(base_vacia_pg, tmp_path):
    _escribir(tmp_path / "base", "0001_a.sql", "CREATE TABLE traza.a (id int);")
    _escribir(tmp_path / "base", "0002_mala.sql", "CREATE TABLE traza.b (id int); SELECT 1 / 0;")
    with base_vacia_pg.propietario() as conn:
        with pytest.raises(errors.DivisionByZero):
            _migrar_en(conn, tmp_path)
        assert conn.execute("SELECT nombre FROM traza.migracion_aplicada").fetchall() == [("0001_a.sql",)]
        assert conn.execute("SELECT to_regclass('traza.b')").fetchone()[0] is None, "la transacción se revirtió completa"
        _escribir(tmp_path / "base", "0002_mala.sql", "CREATE TABLE traza.b (id int);")
        assert _migrar_en(conn, tmp_path) == ["nucleo/0002_mala.sql"]


def test_una_migracion_que_borra_no_se_aplica(base_vacia_pg, tmp_path):
    _escribir(tmp_path / "base", "0001_a.sql", "CREATE TABLE traza.a (id int);")
    _escribir(tmp_path / "base", "0002_borra.sql", "DELETE FROM traza.a;")
    with base_vacia_pg.propietario() as conn:
        with pytest.raises(MigracionInvalida, match="nada se borra"):
            _migrar_en(conn, tmp_path)
        assert conn.execute("SELECT to_regclass('traza.a')").fetchone()[0] is None, "ni siquiera la anterior: se valida todo antes"


def test_el_migrador_exige_autocommit(base_vacia_pg):
    with psycopg.connect(base_vacia_pg.conninfo_admin) as conn:
        with pytest.raises(MigracionInvalida, match="autocommit"):
            migrar(conn)


# ------------------------------------------------------------ la API sobre PostgreSQL

def test_la_api_sirve_lo_mismo_con_postgres_que_con_json(base_pg, personas, escribir_config):
    from fastapi.testclient import TestClient
    from psycopg.conninfo import conninfo_to_dict

    from app.main import crear_app
    from app.nucleo import datos

    servidor = conninfo_to_dict(base_pg.conninfo_conexion)
    url = f"postgresql://traza_conexion:{CLAVE_CONEXION}@{servidor['host']}:{servidor['port']}/{base_pg.nombre}"
    rutas = ["/api/identidad/beneficiarios", "/api/identidad/usuarios", "/api/registro/negocios",
             "/api/entregas/entregas", "/api/ingesta/registros-ayuda", "/api/observatorio/zonas"]
    respuestas: dict[str, dict] = {}
    for backend in ("json", "postgres"):
        escribir_config(datos__backend=backend, database__url=url)
        datos.reiniciar()
        with TestClient(crear_app()) as api:
            assert api.get("/api/health").json()["datos"] == {"backend": backend}
            for persona in ("entidad_a", "entidad_b", "entregador_a", "comerciante_a"):
                c = personas[persona]
                encabezados = {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}
                for ruta in rutas:
                    respuesta = api.get(ruta, headers=encabezados)
                    assert respuesta.status_code == 200, (backend, persona, ruta, respuesta.text)
                    respuestas.setdefault(backend, {})[(persona, ruta)] = respuesta.json()
    assert respuestas["json"] == respuestas["postgres"]
    assert respuestas["postgres"][("entidad_a", "/api/identidad/beneficiarios")]["total"] == 35
    assert db._pool is None, "el pool se cierra al apagar la API"
