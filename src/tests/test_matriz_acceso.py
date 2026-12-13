"""Matriz de acceso por dato: una prueba por fila que intenta romper la política (issue #12).

Cubre CA-2, CA-3, CA-4, CA-10, CA-11, CA-12, CA-13, CA-18, CL-3, CL-4 y CL-5. La matriz es
la de `docs/producto/actores-y-permisos.md` con las decisiones de producto del
2026-12-12 (entregador, roles de entidad, concesiones y registro ciudadano).

Cada prueba corre contra los dos backends (JSON y PostgreSQL). Donde la base ofrece
una garantía que el repositorio no puede mostrar (RLS, permisos de rol, el trigger de
la bitácora) hay además una prueba con SQL directo, marcada `postgres`. Las escrituras
por SQL directo van sin `RETURNING`: con él, una política de lectura estricta taparía
una de escritura floja.

Lo que ya cubría otro archivo no se repite aquí; el reporte de la matriz lo cita:
  CA-11  test_postgres.py::test_delete_y_truncate_fallan_en_toda_tabla (rol de la API
         y administrador, DELETE y TRUNCATE) y ::test_la_auditoria_solo_admite_inserciones
         (UPDATE y DELETE).
  CA-12  test_contrato_datos.py::test_la_verificacion_detecta_una_fila_alterada.
  CA-14  test_contrato_datos.py::test_se_pueden_registrar_hechos_que_no_son_escrituras
         solo prueba que el contrato puede registrar un hecho de lectura; que las rutas
         de lectura lo registren se prueba aquí (xfail, ver abajo).
  Tablas de PostgreSQL sin registrar en el esquema:
         test_postgres.py::test_el_registro_de_esquema_coincide_con_las_columnas_de_la_base.

Los marcadores `xfail(strict=True)` documentan defectos reales encontrados al escribir
la matriz. Cuando se corrija el defecto, la prueba pasará, `strict` la hará fallar y
quien lo corrige quita el marcador en el mismo PR. Los defectos abiertos:
  - el comerciante no lee sus entregas (CA-4);
  - las referencias entre organizaciones no se validan (CL-5, CA-2);
  - un administrador puede dejar sin acceso a un usuario de otra entidad (CA-2);
  - la consulta de datos personales no se audita (CA-14, CL-3);
  - los eventos de acceso quedan sin usuario ni organización en la bitácora (CA-13).
"""

from __future__ import annotations

import base64
import copy
import json
import os
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from psycopg import errors, sql

from app.main import crear_app
from app.modulos.identidad import contrato
from app.nucleo import datos, db, qr
from app.nucleo.claims import Claims
from app.nucleo.datos import esquema
from app.nucleo.datos.cuentas_ficticias import cuentas_ficticias
from app.nucleo.datos.json_store import AlmacenJson, SesionJson
from app.nucleo.datos.postgres_store import AlmacenPostgres, crear_cuenta_acceso
from app.nucleo.datos.protocolo import NoEncontrado, Prohibido, RegistroAnulado, ValorInvalido

from .conftest import uid
from .test_enlace import nuevo_comerciante
from .test_identificador_qr import emitir
from .test_sesion import ANALISTA_A, ANALISTA_B, ingreso

_SISTEMA = {"id", "creado_en", "anulado_en", "anulado_por", "anulado_motivo"}
# Catálogos comunes: los lee cualquier sesión y no tienen organización dueña.
PUBLICAS = tuple(t.nombre for t in esquema.TABLAS.values() if t.publica)  # el catálogo de ofertas: lo lee cualquiera
SIN_DUENO = ("zona", "aviso_tratamiento", *PUBLICAS)
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MENSAJE_CAIDA = "auditoría no disponible (simulado)"
DIRECCION = "Calle 10 # 5-20 (FICTICIA)"

LEER, INSERTAR, ACTUALIZAR = "leer", "insertar", "actualizar"
# Los tres intentos que toda tabla del esquema debe tener probados. La lista es fija a propósito
# y no se deduce de FILAS_DE_LA_MATRIZ, para que quitar una prueba no la deje pasar.
INTENTOS_EXIGIDOS = (LEER, INSERTAR, ACTUALIZAR)

_ESCRITURA_AJENA = (
    "test_matriz_escribir_donde_no_corresponde_se_rechaza_y_donde_corresponde_se_acepta",
    "test_matriz_la_base_rechaza_el_insert_directo_donde_no_corresponde",
)

# Tabla del esquema -> (fila de la matriz, intento -> pruebas que lo intentan). Si una tabla
# nueva entra al esquema, `test_toda_tabla_del_esquema_tiene_su_fila_en_la_matriz` falla hasta que
# se agregue aquí con sus tres intentos (regla 3 de AGENTS.md). El carril dueño de cada tabla
# puede y debe agregar su fila en este archivo, en el mismo PR que la tabla
FILAS_DE_LA_MATRIZ: dict[str, tuple[str, dict[str, tuple[str, ...]]]] = {
    "organizacion": ("Aislamiento entre entidades", {
        LEER: ("test_ca2_una_entidad_no_recibe_filas_de_otra_aunque_no_filtre",
               "test_ca2_la_base_devuelve_cero_filas_de_la_otra_entidad"),
        INSERTAR: ("test_matriz_nadie_crea_ni_modifica_organizaciones_desde_la_aplicacion",),
        ACTUALIZAR: ("test_matriz_nadie_crea_ni_modifica_organizaciones_desde_la_aplicacion",),
    }),
    "usuario_organizacion": ("Aislamiento entre entidades", {
        LEER: ("test_ca2_una_entidad_no_recibe_filas_de_otra_aunque_no_filtre",
               "test_ca2_ninguna_ruta_de_lectura_devuelve_filas_de_la_otra_entidad"),
        INSERTAR: _ESCRITURA_AJENA,
        ACTUALIZAR: ("test_matriz_un_admin_no_modifica_ni_anula_usuarios_de_otra_entidad",),
    }),
    "beneficiario": ("Datos personales del beneficiario", {
        LEER: ("test_matriz_datos_personales_la_entidad_solo_ve_y_escribe_su_padron",
               "test_ca4_cada_comerciante_ve_solo_su_beneficiario_y_no_lo_escribe",
               "test_matriz_datos_personales_el_entregador_no_ve_documento_telefono_ni_direccion",
               "test_matriz_la_ciudadania_no_lee_ninguna_fila"),
        INSERTAR: _ESCRITURA_AJENA,
        ACTUALIZAR: ("test_ca4_cada_comerciante_ve_solo_su_beneficiario_y_no_lo_escribe",
                     "test_matriz_datos_personales_la_entidad_solo_ve_y_escribe_su_padron"),
    }),
    "negocio": ("Datos personales del beneficiario", {
        LEER: ("test_matriz_datos_personales_la_entidad_solo_ve_y_escribe_su_padron",
               "test_cl4_con_varios_negocios_no_ve_ninguno_ajeno"),
        INSERTAR: _ESCRITURA_AJENA,
        ACTUALIZAR: ("test_matriz_datos_personales_la_entidad_solo_ve_y_escribe_su_padron",),
    }),
    "registro_ayuda": ("Datos personales del beneficiario", {
        LEER: ("test_matriz_datos_personales_la_entidad_solo_ve_y_escribe_su_padron",
               "test_matriz_datos_personales_quien_no_opera_no_ve_el_registro_de_ayuda_ni_su_direccion"),
        INSERTAR: _ESCRITURA_AJENA,
        ACTUALIZAR: ("test_matriz_datos_personales_la_entidad_solo_ve_y_escribe_su_padron",),
    }),
    "entregador": ("Jornadas y entregas (entregador)", {
        LEER: ("test_ca3_un_entregador_no_lee_ni_modifica_la_entrega_de_otro",),
        INSERTAR: _ESCRITURA_AJENA,
        ACTUALIZAR: ("test_ca3_un_entregador_no_lee_ni_modifica_la_entrega_de_otro",),
    }),
    "programa": ("Jornadas y entregas", {
        LEER: ("test_matriz_jornadas_y_entregas_la_entidad_solo_las_suyas",),
        INSERTAR: _ESCRITURA_AJENA,
        ACTUALIZAR: ("test_matriz_jornadas_y_entregas_el_entregador_no_crea_ni_asigna",),
    }),
    "jornada": ("Jornadas y entregas", {
        LEER: ("test_matriz_jornadas_y_entregas_la_entidad_solo_las_suyas",),
        INSERTAR: _ESCRITURA_AJENA,
        ACTUALIZAR: ("test_matriz_jornadas_y_entregas_la_entidad_solo_las_suyas",),
    }),
    "entrega": ("Jornadas y entregas", {
        LEER: ("test_matriz_jornadas_y_entregas_la_entidad_solo_las_suyas",
               "test_ca3_un_entregador_no_lee_ni_modifica_la_entrega_de_otro",
               "test_ca4_el_comerciante_no_lee_datos_de_la_operacion"),
        INSERTAR: _ESCRITURA_AJENA,
        ACTUALIZAR: ("test_ca3_un_entregador_no_lee_ni_modifica_la_entrega_de_otro",
                     "test_matriz_jornadas_y_entregas_el_entregador_no_crea_ni_asigna"),
    }),
    "zona": ("Cifras por zona", {
        LEER: ("test_matriz_cifras_por_zona_las_lee_cualquier_sesion_y_nadie_las_escribe",),
        INSERTAR: ("test_matriz_cifras_por_zona_las_lee_cualquier_sesion_y_nadie_las_escribe",),
        ACTUALIZAR: ("test_matriz_cifras_por_zona_las_lee_cualquier_sesion_y_nadie_las_escribe",),
    }),
    "aviso_tratamiento": ("Aviso de tratamiento de datos y su aceptación", {
        LEER: ("test_matriz_aviso_toda_sesion_lee_las_versiones_y_la_ciudadania_ninguna",),
        INSERTAR: ("test_matriz_aviso_nadie_publica_ni_cambia_una_version_desde_la_aplicacion",),
        ACTUALIZAR: ("test_matriz_aviso_nadie_publica_ni_cambia_una_version_desde_la_aplicacion",),
    }),
    "aceptacion_aviso": ("Aviso de tratamiento de datos y su aceptación", {
        LEER: ("test_matriz_aceptacion_la_ve_quien_ve_al_beneficiario_y_nadie_mas",),
        INSERTAR: ("test_matriz_aceptacion_solo_la_registra_quien_opera_el_padron_del_beneficiario",),
        ACTUALIZAR: ("test_matriz_aceptacion_no_se_edita_y_solo_la_anula_su_entidad",),
    }),
    "concesion": ("Concesión de lectura entre entidades", {
        LEER: ("test_matriz_concesion_la_ven_solo_los_admin_de_las_dos_entidades",),
        INSERTAR: ("test_matriz_concesion_solo_la_da_el_admin_de_la_duena_a_su_nombre",),
        ACTUALIZAR: ("test_matriz_concesion_solo_la_anula_el_admin_de_la_duena_y_no_cambia_sus_terminos",),
    }),
    "oferta": ("Catálogo de ofertas (público)", {
        LEER: ("test_matriz_oferta_la_lee_cualquiera_y_nadie_la_escribe",),
        INSERTAR: ("test_matriz_oferta_la_lee_cualquiera_y_nadie_la_escribe",),
        ACTUALIZAR: ("test_matriz_oferta_la_lee_cualquiera_y_nadie_la_escribe",),
    }),
    "aviso_oferta": ("Aviso de oferta confirmado por la entidad", {
        LEER: ("test_matriz_aviso_oferta_lo_ven_la_entidad_duena_y_el_comerciante_del_negocio",),
        INSERTAR: ("test_matriz_aviso_oferta_solo_lo_confirma_quien_opera_la_entidad_a_su_nombre",),
        ACTUALIZAR: ("test_matriz_aviso_oferta_solo_lo_anula_quien_opera_la_entidad_y_no_cambia",),
    }),
    "identificador_qr": ("QR", {
        LEER: ("test_matriz_qr_solo_lo_ve_el_comerciante_dueno",),
        INSERTAR: ("test_matriz_qr_solo_su_comerciante_lo_crea_y_solo_para_su_beneficiario",
                   "test_matriz_qr_la_base_rechaza_el_insert_directo_que_no_corresponde"),
        ACTUALIZAR: ("test_matriz_qr_nadie_revoca_el_de_otro",
                     "test_matriz_qr_la_base_no_deja_revocar_el_de_otro"),
    }),
    "toma_registro": ("Registro que el comerciante hizo por su cuenta (toma)", {
        LEER: ("test_matriz_toma_la_ve_solo_la_entidad_que_la_hizo",),
        INSERTAR: ("test_matriz_toma_solo_la_hace_quien_opera_su_entidad_a_su_nombre_sobre_un_registro_ciudadano",
                   "test_matriz_toma_la_base_rechaza_el_insert_directo_que_no_corresponde"),
        ACTUALIZAR: ("test_matriz_toma_solo_la_anula_quien_opera_la_entidad_que_la_hizo",
                     "test_matriz_toma_la_base_no_deja_anular_la_de_otra_entidad_ni_editarla"),
    }),
}


# ------------------------------------------------------------------ entorno

@dataclass
class Entorno:
    """Un almacén activo y, si es PostgreSQL, su base desechable para SQL directo."""

    backend: str
    almacen: Any
    base: Any = None

    def sesion(self, claims: Claims):
        return self.almacen.sesion(claims)


@pytest.fixture(params=["json", pytest.param("postgres", marks=pytest.mark.postgres)])
def entorno(request) -> Entorno:
    if request.param == "json":
        nuevo, base = AlmacenJson(), None
    else:
        base = request.getfixturevalue("base_pg")
        nuevo = AlmacenPostgres(pool=base.pool)
    datos.reiniciar(nuevo)
    return Entorno(request.param, nuevo, base)


@pytest.fixture
def api(entorno, escribir_config):
    """La API sobre el almacén de `entorno`, con las cabeceras de sesión simulada."""
    if entorno.backend == "postgres":
        escribir_config(datos__backend="postgres")
    with TestClient(crear_app(), base_url="https://testserver") as cliente:
        yield cliente


@pytest.fixture
def actores(personas, ids) -> dict[str, Claims]:
    """Las personas de la semilla y dos más con claims propios: consulta de A y admin de B."""
    return {
        **personas,
        "consulta_a": Claims(uuid.uuid4(), UUID(ids.org_a), "consulta"),
        "admin_b": Claims(uuid.uuid4(), UUID(ids.org_b), "admin"),
    }


def cabeceras(claims: Claims) -> dict[str, str]:
    return {
        "X-Traza-Usuario": str(claims.usuario_id),
        "X-Traza-Organizacion": str(claims.organizacion_id),
        "X-Traza-Rol": str(claims.rol),
    }


def rutas_de(app, prefijo: str) -> dict[str, str]:
    """Rutas de lectura por tabla, leídas del esquema OpenAPI: `listar` (sin id) u `obtener` (con {id})."""
    resultado: dict[str, str] = {}
    for ruta, metodos in app.openapi()["paths"].items():
        operacion = metodos.get("get")
        coincide = re.match(rf"^{prefijo}_(.+?)_api_", operacion["operationId"]) if operacion else None
        if coincide and coincide.group(1) in esquema.TABLAS and ruta.endswith("/{id}") == (prefijo == "obtener"):
            resultado[coincide.group(1)] = ruta
    return resultado


def org_de(t: esquema.Tabla, fila: dict) -> str | None:
    return fila["id"] if t.nombre == "organizacion" else fila.get("organizacion_id")


def beneficiario_nuevo(org: str, **extra) -> dict:
    return {"organizacion_id": org, "seudonimo_documento": os.urandom(32), "version_llave": 1, **extra}


def copia(semilla, tabla: str, org: str, **cambios) -> dict:
    """Una fila nueva con los valores de una de la semilla, para intentar insertarla."""
    filas = semilla[tabla]
    fila = next((f for f in filas if f.get("organizacion_id") == org), filas[0])
    return {**{k: v for k, v in fila.items() if k not in _SISTEMA}, "organizacion_id": org, **cambios}


def ids_de(e, claims: Claims, modulo: str, tabla: str) -> set[str]:
    t = esquema.tabla(tabla)
    with e.sesion(claims) as s:
        return {f[t.pk] for f in s.repo(modulo).listar(tabla, incluir_anuladas=True)}


def existentes(e, actores) -> dict[str, set[str]]:
    """Todo lo que existe en las dos organizaciones, visto por un administrador de A y un operador de B."""
    vistas: dict[str, set[str]] = {n: set() for n in esquema.TABLAS}
    for quien in ("admin_a", "entidad_b"):
        for t in esquema.TABLAS.values():
            vistas[t.nombre] |= ids_de(e, actores[quien], t.modulo, t.nombre)
    return vistas


def ocultas_para(e, actores, quien: str) -> list[tuple[esquema.Tabla, str]]:
    """Filas que existen pero `quien` no ve (sin contar las zonas, que ve cualquier sesión)."""
    todo = existentes(e, actores)
    return [
        (t, pk) for t in esquema.TABLAS.values() if t.nombre not in SIN_DUENO
        for pk in sorted(todo[t.nombre] - ids_de(e, actores[quien], t.modulo, t.nombre))
    ]


def segundo_entregador(e, actores, ids) -> tuple[Claims, str, str]:
    """Un segundo entregador de la entidad A con la entrega de Marta asignada. Devuelve claims, su id y la entrega."""
    usuario = str(uuid.uuid4())
    with e.sesion(actores["admin_a"]) as s:
        s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": usuario, "organizacion_id": ids.org_a, "rol": "entregador",
            "nombre_visible": "Entregador Dos (FICTICIO)",
        })
        entregador = s.repo("identidad").insertar("entregador", {"organizacion_id": ids.org_a, "usuario_id": usuario})
    entrega = ids.entregas[ids.marta]
    with e.sesion(actores["entidad_a"]) as s:
        s.repo("entregas").actualizar("entrega", entrega, {"entregador_id": entregador["id"], "estado": "asignada"})
    return Claims(UUID(usuario), UUID(ids.org_a), "entregador"), entregador["id"], entrega


def segundo_comerciante(e, actores, ids) -> Claims:
    """Marta pasa a tener cuenta de comerciante en la entidad A."""
    usuario = str(uuid.uuid4())
    with e.sesion(actores["admin_a"]) as s:
        s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": usuario, "organizacion_id": ids.org_a, "rol": "comerciante",
            "nombre_visible": "Marta Comerciante (FICTICIO)",
        })
    with e.sesion(actores["entidad_a"]) as s:
        s.repo("identidad").actualizar("beneficiario", ids.marta, {"usuario_id": usuario})
    return Claims(UUID(usuario), UUID(ids.org_a), "comerciante")


def intento(accion: Callable[[], Any]) -> str:
    """Lo que pasó al intentar algo, como texto comparable: 'OK' o el error sin identificadores."""
    try:
        accion()
    except Exception as error:  # noqa: BLE001 - se compara el error, cualquiera sea
        return f"{type(error).__name__}: {_UUID.sub('ID', str(error))}"
    return "OK"


def registro_con_direccion(e, actores, ids) -> str:
    """Un registro de ayuda de la entidad A con dirección, el dato que quien no opera no debe ver."""
    with e.sesion(actores["entidad_a"]) as s:
        fila = s.repo("ingesta").insertar("registro_ayuda", {
            "beneficiario_id": ids.juan, "negocio_id": ids.negocios[ids.juan], "ciudad": "Cali",
            "direccion": DIRECCION, "tipo_apoyo": "bono de arriendo", "archivo_origen": "prueba-matriz.csv",
        })
    assert fila["direccion"] == DIRECCION
    return fila["id"]


def accion_de_auditoria_en_a(e, actores, ids) -> None:
    """Una acción del operador de A que deja entradas en la bitácora de A: el cero de otros no es por falta de datos."""
    with e.sesion(actores["entidad_a"]) as s:
        s.repo("registro").actualizar("negocio", ids.negocios[ids.marta], {"actividad": "venta de jugos"})
    with e.sesion(actores["admin_a"]) as s:
        assert len(s.repo("auditoria").listar_auditoria()) >= 1


def entregador_de_b(e, actores, ids) -> tuple[Claims, str]:
    """Un entregador de la entidad B (creado por su administrador). Devuelve sus claims y su id."""
    usuario = str(uuid.uuid4())
    with e.sesion(actores["admin_b"]) as s:
        s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": usuario, "organizacion_id": ids.org_b, "rol": "entregador",
            "nombre_visible": "Entregador de B (FICTICIO)",
        })
        fila = s.repo("identidad").insertar("entregador", {"organizacion_id": ids.org_b, "usuario_id": usuario})
    return Claims(UUID(usuario), UUID(ids.org_b), "entregador"), fila["id"]


def programa_de(semilla, org: str) -> str:
    return next(f["id"] for f in semilla["programa"] if f["organizacion_id"] == org)


def de_la_entidad(semilla, tabla: str, org: str) -> set[str]:
    """Ids de la semilla que la entidad `org` ve en `tabla`, sin fijar cuántos son.

    Son los de su organización y, en `beneficiario` y `negocio`, los del registro ciudadano que tiene
    tomado hoy (una toma sin anular). Así la prueba sigue exacta cuando la semilla crece.
    """
    propios = {f["id"] for f in semilla[tabla] if f["organizacion_id"] == org}
    tomados = {t["beneficiario_id"] for t in semilla["toma_registro"] if t["organizacion_id"] == org and t["anulado_en"] is None}
    if tabla == "beneficiario":
        return propios | tomados
    if tabla == "aceptacion_aviso":
        return propios | {f["id"] for f in semilla["aceptacion_aviso"] if f["beneficiario_id"] in tomados}
    if tabla == "negocio":
        return propios | {f["id"] for f in semilla["negocio"] if f["beneficiario_id"] in tomados}
    return propios


def auditoria_cruda(e) -> list[dict]:
    """Todas las filas de la bitácora tal como están guardadas, sin la política de lectura (para comprobar lo que se escribió)."""
    if e.backend == "json":
        return copy.deepcopy(e.almacen._auditoria)
    with e.base.admin() as conn:
        cursor = conn.execute(
            "SELECT id, ocurrido_en, usuario_id, organizacion_id, rol, accion, entidad, entidad_id, detalle"
            " FROM traza.auditoria ORDER BY id")
        columnas = [c.name for c in cursor.description]
        return [dict(zip(columnas, fila)) for fila in cursor.fetchall()]


@pytest.fixture
def cuentas_listas(entorno) -> None:
    """Las cuentas ficticias de inicio de sesión. En JSON ya existen; en PostgreSQL las crea el administrador."""
    if entorno.backend == "postgres":
        with entorno.base.admin() as conn:
            for cuenta in cuentas_ficticias():
                crear_cuenta_acceso(conn, **cuenta)


# ============================================================ CA-2, dos entidades

PAREJAS = [
    ("entidad_a", "org_b"), ("admin_a", "org_b"), ("consulta_a", "org_b"),
    ("entidad_b", "org_a"), ("admin_b", "org_a"),
]


@pytest.mark.parametrize("quien,ajena", PAREJAS)
def test_ca2_una_entidad_no_recibe_filas_de_otra_aunque_no_filtre(entorno, actores, ids, quien, ajena):
    org_ajena = getattr(ids, ajena)
    dueno = actores["entidad_b" if ajena == "org_b" else "entidad_a"]
    # La otra entidad tiene registros propios en estas tablas: el cero no es por falta de datos.
    ajenas = {t.nombre: ids_de(entorno, dueno, t.modulo, t.nombre) for t in esquema.TABLAS.values()}
    assert all(ajenas[n] for n in ("organizacion", "usuario_organizacion", "beneficiario", "negocio", "programa"))

    with entorno.sesion(actores[quien]) as s:
        for t in esquema.TABLAS.values():
            if t.nombre in SIN_DUENO:
                continue  # catálogo común: no tiene dueño
            repo = s.repo(t.modulo)
            vistas = repo.listar(t.nombre, incluir_anuladas=True)
            assert [f for f in vistas if org_de(t, f) == org_ajena] == [], t.nombre
            if "organizacion_id" in t.por_nombre:
                assert repo.listar(t.nombre, filtros={"organizacion_id": org_ajena}, incluir_anuladas=True) == [], t.nombre
            for pk in ajenas[t.nombre]:
                assert repo.obtener(t.nombre, pk) is None, (t.nombre, pk)


@pytest.mark.postgres
@pytest.mark.parametrize("quien,ajena", PAREJAS)
def test_ca2_la_base_devuelve_cero_filas_de_la_otra_entidad(base_pg, actores, ids, quien, ajena):
    """SQL directo con los claims de la entidad, sin la capa de repositorio y sin filtrar por entidad."""
    org_ajena = getattr(ids, ajena)
    dueno = actores["entidad_b" if ajena == "org_b" else "entidad_a"]
    tablas = [t for t in esquema.TABLAS.values() if t.nombre not in SIN_DUENO]
    columna = {t.nombre: ("id" if t.nombre == "organizacion" else "organizacion_id") for t in tablas}
    columna["auditoria"] = "organizacion_id"
    with db.transaccion(dueno, pool=base_pg.pool) as conn:
        conn.execute("INSERT INTO traza.auditoria (accion, entidad) VALUES ('prueba.matriz', 'prueba')")

    nombres = [t.nombre for t in tablas] + ["auditoria"]
    with base_pg.admin() as admin:
        reales = {
            n: admin.execute(
                sql.SQL("SELECT count(*) FROM {} WHERE {} = %s").format(sql.Identifier("traza", n), sql.Identifier(columna[n])),
                (org_ajena,),
            ).fetchone()[0]
            for n in nombres
        }
    assert reales["beneficiario"] > 0 and reales["negocio"] > 0 and reales["registro_ayuda"] + reales["programa"] > 0
    assert reales["auditoria"] > 0

    with db.transaccion(actores[quien], pool=base_pg.pool) as conn:
        for n in nombres:
            ref = sql.Identifier("traza", n)
            filtrada = conn.execute(
                sql.SQL("SELECT count(*) AS n FROM {} WHERE {} = %s").format(ref, sql.Identifier(columna[n])), (org_ajena,)
            ).fetchone()["n"]
            assert filtrada == 0, n
            todas = conn.execute(sql.SQL("SELECT * FROM {}").format(ref)).fetchall()
            assert [f for f in todas if str(f[columna[n]]) == org_ajena] == [], n


@pytest.mark.parametrize("quien,ajena", PAREJAS)
def test_ca2_ninguna_ruta_de_lectura_devuelve_filas_de_la_otra_entidad(entorno, api, actores, ids, quien, ajena):
    org_ajena = getattr(ids, ajena)
    dueno = actores["entidad_b" if ajena == "org_b" else "entidad_a"]
    with entorno.sesion(dueno) as s:
        s.repo("identidad").auditar("prueba.matriz", "beneficiario")  # para que su auditoría tenga algo
    rutas = rutas_de(api.app, "listar")
    rutas.pop("zona")
    assert {"beneficiario", "negocio", "programa", "registro_ayuda"} <= set(rutas)

    for tabla, ruta in rutas.items():
        propia = api.get(ruta, headers=cabeceras(dueno)).json()
        if tabla in ("beneficiario", "negocio", "programa"):
            assert propia["total"] > 0, f"{ruta}: la otra entidad debería tener registros"
        for fila in api.get(ruta, headers=cabeceras(actores[quien])).json()["datos"]:
            assert org_de(esquema.tabla(tabla), fila) != org_ajena, ruta
    # La bitácora de la otra entidad existe y tampoco llega.
    assert api.get("/api/auditoria/eventos", headers=cabeceras(actores["admin_b" if ajena == "org_b" else "admin_a"])).json()["total"] > 0
    for fila in api.get("/api/auditoria/eventos", headers=cabeceras(actores[quien])).json()["datos"]:
        assert fila["organizacion_id"] != org_ajena


# ============================================================ CA-3, entregadores

def test_ca3_un_entregador_no_lee_ni_modifica_la_entrega_de_otro(entorno, actores, ids):
    e1 = actores["entregador_a"]
    e2, e2_id, ajena = segundo_entregador(entorno, actores, ids)
    propia = ids.entregas[ids.juan]

    with entorno.sesion(e1) as s:
        entregas = s.repo("entregas")
        # Lee: solo la suya, aunque pida a ciegas, por id o filtrando por el otro entregador.
        assert [f["id"] for f in entregas.listar("entrega", incluir_anuladas=True)] == [propia]
        assert entregas.obtener("entrega", ajena) is None
        assert entregas.listar("entrega", filtros={"entregador_id": e2_id}, incluir_anuladas=True) == []
        # Modifica: ni el estado, ni quedársela, ni anularla.
        with pytest.raises((NoEncontrado, Prohibido)):
            entregas.actualizar("entrega", ajena, {"estado": "confirmada"})
        with pytest.raises((NoEncontrado, Prohibido)):
            entregas.actualizar("entrega", ajena, {"entregador_id": ids.entregador})
        with pytest.raises((NoEncontrado, Prohibido)):
            entregas.anular("entrega", ajena, "no me corresponde")
        # Tampoco ve ni toca a su colega.
        identidad = s.repo("identidad")
        assert [f["id"] for f in identidad.listar("entregador", incluir_anuladas=True)] == [ids.entregador]
        assert identidad.obtener("entregador", e2_id) is None
        with pytest.raises((NoEncontrado, Prohibido)):
            identidad.anular("entregador", e2_id, "no me corresponde")

    # La entrega ajena quedó como estaba.
    with entorno.sesion(actores["entidad_a"]) as s:
        fila = s.repo("entregas").obtener("entrega", ajena)
    assert (fila["entregador_id"], fila["estado"], fila["anulado_en"]) == (e2_id, "asignada", None)

    # Y al revés: el segundo entregador solo ve la que le asignaron.
    with entorno.sesion(e2) as s:
        assert [f["id"] for f in s.repo("entregas").listar("entrega", incluir_anuladas=True)] == [ajena]
        assert s.repo("entregas").obtener("entrega", propia) is None
        with pytest.raises((NoEncontrado, Prohibido)):
            s.repo("entregas").actualizar("entrega", propia, {"estado": "confirmada"})


@pytest.mark.postgres
def test_ca3_la_base_rechaza_al_entregador_que_toca_la_entrega_de_otro(base_pg, actores, ids):
    e2_claims, e2_id, ajena = segundo_entregador(AlmacenPostgres(pool=base_pg.pool), actores, ids)
    e1 = actores["entregador_a"]
    with db.transaccion(e1, pool=base_pg.pool) as conn:
        assert conn.execute("SELECT count(*) AS n FROM traza.entrega WHERE id = %s", (ajena,)).fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM traza.entregador WHERE id = %s", (e2_id,)).fetchone()["n"] == 0
        assert conn.execute(
            "UPDATE traza.entrega SET estado = 'confirmada' WHERE id = %s RETURNING id", (ajena,)).fetchall() == []
        assert conn.execute(
            "UPDATE traza.entrega SET entregador_id = %s WHERE id = %s RETURNING id", (ids.entregador, ajena)).fetchall() == []
    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(e1, pool=base_pg.pool) as conn:
            conn.execute(
                "INSERT INTO traza.entrega (organizacion_id, jornada_id, beneficiario_id, entregador_id, estado)"
                " VALUES (%s, %s, %s, %s, 'asignada')", (ids.org_a, ids.jornada, ids.marta, ids.entregador))
    with base_pg.admin() as admin:
        estado, dueno = admin.execute("SELECT estado, entregador_id FROM traza.entrega WHERE id = %s", (ajena,)).fetchone()
    assert (estado, str(dueno)) == ("asignada", e2_id)
    assert e2_claims.rol == "entregador"


def test_ca3_por_la_api_el_entregador_solo_recibe_su_entrega(entorno, api, actores, ids):
    _, e2_id, ajena = segundo_entregador(entorno, actores, ids)
    h = cabeceras(actores["entregador_a"])
    assert [f["id"] for f in api.get("/api/entregas/entregas", headers=h).json()["datos"]] == [ids.entregas[ids.juan]]
    assert api.get(f"/api/entregas/entregas/{ajena}", headers=h).status_code == 404
    assert api.get(f"/api/identidad/entregadores/{e2_id}", headers=h).status_code == 404


# ======================================================== CA-4 y CL-4, comerciantes

def test_ca4_cada_comerciante_ve_solo_su_beneficiario_y_no_lo_escribe(entorno, actores, ids):
    c1, c2 = actores["comerciante_a"], segundo_comerciante(entorno, actores, ids)
    assert ids_de(entorno, c1, "identidad", "beneficiario") == {ids.juan}
    assert ids_de(entorno, c2, "identidad", "beneficiario") == {ids.marta}
    with entorno.sesion(c1) as s:
        repo = s.repo("identidad")
        assert repo.obtener("beneficiario", ids.marta) is None and repo.obtener("beneficiario", ids.pedro) is None
        assert repo.listar("beneficiario", filtros={"usuario_id": str(c2.usuario_id)}, incluir_anuladas=True) == []
        # No escribe: ni su propio registro ni el ajeno ni uno nuevo.
        with pytest.raises(Prohibido):
            repo.insertar("beneficiario", beneficiario_nuevo(ids.org_a))
        with pytest.raises(Prohibido):
            repo.actualizar("beneficiario", ids.juan, {"version_llave": 2})
        with pytest.raises(Prohibido):
            repo.anular("beneficiario", ids.juan, "prueba")
        with pytest.raises(NoEncontrado):
            repo.actualizar("beneficiario", ids.marta, {"version_llave": 2})
        with pytest.raises(NoEncontrado):
            repo.anular("beneficiario", ids.pedro, "prueba")


def test_ca4_el_comerciante_no_lee_datos_de_la_operacion(entorno, actores, ids):
    c1 = actores["comerciante_a"]
    registro = registro_con_direccion(entorno, actores, ids)  # tiene el beneficiario de Juan: aun así es de la operación
    accion_de_auditoria_en_a(entorno, actores, ids)
    with entorno.sesion(actores["entidad_a"]) as s:  # control: lo que el operador ve y el comerciante no
        assert s.repo("entregas").listar("programa") and s.repo("entregas").listar("jornada")
        assert s.repo("identidad").listar("entregador") and s.repo("ingesta").obtener("registro_ayuda", registro)
    with entorno.sesion(c1) as s:
        assert s.repo("entregas").listar("programa", incluir_anuladas=True) == []
        assert s.repo("entregas").listar("jornada", incluir_anuladas=True) == []
        assert s.repo("ingesta").listar("registro_ayuda", incluir_anuladas=True) == []
        assert s.repo("ingesta").obtener("registro_ayuda", registro) is None
        assert s.repo("identidad").listar("entregador", incluir_anuladas=True) == []
        assert {f["beneficiario_id"] for f in s.repo("entregas").listar("entrega", incluir_anuladas=True)} <= {ids.juan}
        usuarios = s.repo("identidad").listar("usuario_organizacion", incluir_anuladas=True)
        assert {f["usuario_id"] for f in usuarios} == {str(c1.usuario_id)}
        assert [f["id"] for f in s.repo("identidad").listar("organizacion")] == [ids.org_a]
        assert s.repo("auditoria").listar_auditoria() == []


def agregar_negocios(entorno, actores, ids, cantidad: int = 2) -> set[str]:
    """Negocios nuevos de Juan; devuelve todos los suyos."""
    with entorno.sesion(actores["entidad_a"]) as s:
        nuevos = {
            s.repo("registro").insertar("negocio", {"beneficiario_id": ids.juan, "nombre": f"Local {i} (FICTICIO)"})["id"]
            for i in range(cantidad)
        }
    return nuevos | {ids.negocios[ids.juan]}


def test_cl4_con_varios_negocios_no_ve_ninguno_ajeno(entorno, actores, ids):
    """El comerciante lee sus negocios (la política `negocio` ya tiene la rama del beneficiario propio): con varios
    negocios suyos, `visibles` no es vacío y ninguno ajeno se cuela."""
    propios = agregar_negocios(entorno, actores, ids)
    ajenos = {ids.negocios[ids.marta], ids.negocios[ids.pedro]}
    with entorno.sesion(actores["comerciante_a"]) as s:
        visibles = {n["id"] for n in s.repo("registro").listar("negocio", incluir_anuladas=True)}
        for ajeno in ajenos:
            assert s.repo("registro").obtener("negocio", ajeno) is None
    assert visibles, "el comerciante debe leer al menos sus negocios: si no, la prueba no prueba nada"
    assert not visibles & ajenos
    assert visibles <= propios


def test_cl4_con_varios_negocios_ve_todos_los_suyos(entorno, actores, ids):
    propios = agregar_negocios(entorno, actores, ids)
    with entorno.sesion(actores["comerciante_a"]) as s:
        visibles = {n["id"] for n in s.repo("registro").listar("negocio", incluir_anuladas=True)}
    assert visibles == propios


def test_ca4_el_comerciante_lee_sus_negocios(entorno, actores, ids):
    with entorno.sesion(actores["comerciante_a"]) as s:
        assert [n["id"] for n in s.repo("registro").listar("negocio")] == [ids.negocios[ids.juan]]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "defecto: la matriz dice que el comerciante ve las entregas suyas, pero la política entrega_ver "
    "(entregas/migraciones/0001 y nucleo/datos/politicas.py) solo cubre a la entidad y al entregador asignado."))
def test_matriz_jornadas_y_entregas_el_comerciante_ve_las_suyas(entorno, actores, ids):
    with entorno.sesion(actores["comerciante_a"]) as s:
        assert [e["id"] for e in s.repo("entregas").listar("entrega")] == [ids.entregas[ids.juan]]


# ===================================================== CL-5, inexistente o ajeno

@pytest.mark.parametrize("quien", ["entidad_a", "admin_a", "consulta_a", "entidad_b", "comerciante_a", "entregador_a"])
def test_cl5_registro_inexistente_y_ajeno_dan_la_misma_respuesta(entorno, actores, quien):
    ocultas = ocultas_para(entorno, actores, quien)
    assert len(ocultas) >= 5, "debe haber registros que existen y la sesión no ve"
    with entorno.sesion(actores[quien]) as s:
        for t, pk in ocultas:
            repo = s.repo(t.modulo)
            inexistente = str(uuid.uuid4())
            assert repo.obtener(t.nombre, pk) is None and repo.obtener(t.nombre, inexistente) is None, t.nombre
            assert repo.listar(t.nombre, filtros={t.pk: pk}, incluir_anuladas=True) == []
            assert repo.listar(t.nombre, filtros={t.pk: inexistente}, incluir_anuladas=True) == []
            mensajes = []
            for objetivo in (pk, inexistente):
                with pytest.raises(NoEncontrado) as error:
                    repo.anular(t.nombre, objetivo, "prueba de CL-5")
                mensajes.append(str(error.value).replace(objetivo, "ID"))
            assert mensajes[0] == mensajes[1], t.nombre


@pytest.mark.parametrize("quien", ["entidad_a", "entidad_b", "comerciante_a", "entregador_a"])
def test_cl5_por_la_api_registro_inexistente_y_ajeno_dan_la_misma_respuesta(entorno, api, actores, quien):
    ocultas = ocultas_para(entorno, actores, quien)
    rutas = rutas_de(api.app, "obtener")
    assert len(ocultas) >= 5
    h = cabeceras(actores[quien])
    # Sin ruta de lectura por id no hay por dónde filtrar: la aceptación del aviso solo se lee por el repositorio
    # las concesiones solo se listan (/api/identidad/concesiones) y el aviso de oferta se confirma por la ruta de oferta. Cualquier otra tabla sin ruta es un hueco.
    assert {t.nombre for t, _ in ocultas if t.nombre not in rutas} <= {"aceptacion_aviso", "concesion", "aviso_oferta"}
    for t, pk in ocultas:
        if t.nombre not in rutas:
            continue
        ajeno = api.get(rutas[t.nombre].replace("{id}", pk), headers=h)
        inexistente = api.get(rutas[t.nombre].replace("{id}", str(uuid.uuid4())), headers=h)
        assert (ajeno.status_code, ajeno.json()) == (404, {"detail": "No encontrado."}), t.nombre
        assert (inexistente.status_code, inexistente.json()) == (ajeno.status_code, ajeno.json()), t.nombre
        for cabecera in ("content-type", "content-length", "cache-control"):
            assert ajeno.headers.get(cabecera) == inexistente.headers.get(cabecera), (t.nombre, cabecera)


# ==================================================== filas de la matriz (CA-10)

def test_matriz_datos_personales_la_entidad_solo_ve_y_escribe_su_padron(entorno, actores, ids, semilla):
    a, b = actores["entidad_a"], actores["entidad_b"]
    for tabla, modulo in (("beneficiario", "identidad"), ("negocio", "registro"), ("registro_ayuda", "ingesta")):
        vistas_a, vistas_b = ids_de(entorno, a, modulo, tabla), ids_de(entorno, b, modulo, tabla)
        assert vistas_a == de_la_entidad(semilla, tabla, ids.org_a), tabla
        assert vistas_b == de_la_entidad(semilla, tabla, ids.org_b), tabla
        assert vistas_a and vistas_b, f"{tabla}: las dos entidades tienen filas, el cero de la otra no es falta de datos"
        assert not vistas_a & vistas_b, f"{tabla}: ninguna fila la ven las dos entidades"
    beneficiarios_a = ids_de(entorno, a, "identidad", "beneficiario")
    beneficiarios_b = ids_de(entorno, b, "identidad", "beneficiario")
    assert {ids.juan, ids.marta} <= beneficiarios_a and ids.pedro not in beneficiarios_a
    assert ids.pedro in beneficiarios_b and not {ids.juan, ids.marta} & beneficiarios_b
    # Un registro ciudadano lo ve solo la entidad que lo tomó: la Fundación, el suyo; la Alcaldía, ninguno.
    assert ids.ciudadano1 in beneficiarios_b
    assert not {ids.ciudadano1, ids.ciudadano2, ids.ciudadano3} & beneficiarios_a
    assert not {ids.ciudadano2, ids.ciudadano3} & beneficiarios_b
    registros_b = ids_de(entorno, b, "ingesta", "registro_ayuda")

    with entorno.sesion(a) as s:
        with pytest.raises(Prohibido):
            s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_b))
        with pytest.raises(Prohibido):
            s.repo("registro").insertar("negocio", {
                "organizacion_id": ids.org_b, "beneficiario_id": ids.pedro, "nombre": "Intruso (FICTICIO)"})
        with pytest.raises(Prohibido):
            s.repo("ingesta").insertar("registro_ayuda", copia(semilla, "registro_ayuda", ids.org_b))
        with pytest.raises(NoEncontrado):
            s.repo("ingesta").actualizar("registro_ayuda", sorted(registros_b)[0], {"descripcion": "cambiada"})
        with pytest.raises(NoEncontrado):
            s.repo("registro").actualizar("negocio", ids.negocios[ids.pedro], {"actividad": "cambiada"})
        with pytest.raises(NoEncontrado):
            s.repo("identidad").anular("beneficiario", ids.pedro, "no me corresponde")
    with entorno.sesion(b) as s:
        assert s.repo("identidad").obtener("beneficiario", ids.pedro)["anulado_en"] is None
        assert s.repo("registro").obtener("negocio", ids.negocios[ids.pedro])["actividad"] == "artesanías"
        assert {f["descripcion"] for f in s.repo("ingesta").listar("registro_ayuda")}.isdisjoint({"cambiada"})


def test_matriz_datos_personales_el_entregador_no_ve_documento_telefono_ni_direccion(entorno, api, actores, ids):
    """Decisión del 2026-12-12: solo nombre del negocio y apoyo de la entrega asignada.

    El documento y el teléfono viven en `beneficiario` y la ubicación exacta en `negocio`: nada de eso
    llega al entregador, ni siquiera el beneficiario de la entrega que tiene asignada. La dirección de
    `registro_ayuda` se prueba en la prueba siguiente. La vista positiva (nombre del negocio y apoyo)
    no existe todavía: depende de la función con permisos propios que pide el carril 3 en el #12.
    """
    e1 = actores["entregador_a"]
    asignados = {ids.negocios[ids.juan]}
    with entorno.sesion(actores["entidad_a"]) as s:  # control: lo que el operador ve y el entregador no
        assert s.repo("identidad").obtener("beneficiario", ids.juan)["seudonimo_documento"] is not None
        assert s.repo("identidad").obtener("beneficiario", ids.juan)["contacto_cifrado"] is not None
        assert s.repo("registro").obtener("negocio", ids.negocios[ids.juan])["ubicacion"] is not None
    assert [e["beneficiario_id"] for e in entregas_visibles(entorno, e1)] == [ids.juan], "la entrega asignada existe"

    with entorno.sesion(e1) as s:
        assert s.repo("identidad").listar("beneficiario", incluir_anuladas=True) == []
        assert s.repo("identidad").obtener("beneficiario", ids.juan) is None
        negocios = s.repo("registro").listar("negocio", incluir_anuladas=True)
    assert {n["id"] for n in negocios} <= asignados
    assert all(n["ubicacion"] is None for n in negocios), "ni la dirección exacta"

    h = cabeceras(e1)
    assert api.get("/api/identidad/beneficiarios", headers=h).json()["total"] == 0
    assert api.get(f"/api/identidad/beneficiarios/{ids.juan}", headers=h).status_code == 404
    for n in api.get("/api/registro/negocios", headers=h).json()["datos"]:
        assert n["id"] in asignados and n.get("ubicacion") is None

    if entorno.backend == "postgres":
        with db.transaccion(e1, pool=entorno.base.pool) as conn:
            assert conn.execute("SELECT count(*) AS n FROM traza.beneficiario").fetchone()["n"] == 0
            filas = conn.execute("SELECT id::text AS id, ubicacion IS NULL AS sin_ubicacion FROM traza.negocio").fetchall()
        assert {f["id"] for f in filas} <= asignados and all(f["sin_ubicacion"] for f in filas)


def entregas_visibles(e, claims: Claims) -> list[dict]:
    with e.sesion(claims) as s:
        return s.repo("entregas").listar("entrega", incluir_anuladas=True)


@pytest.mark.parametrize("quien", ["entregador_a", "comerciante_a"])
def test_matriz_datos_personales_quien_no_opera_no_ve_el_registro_de_ayuda_ni_su_direccion(
    entorno, api, actores, ids, semilla, quien
):
    """La dirección vive en `registro_ayuda`, que es dato de la operación: ni el entregador ni el comerciante la leen."""
    registro = registro_con_direccion(entorno, actores, ids)
    with entorno.sesion(actores["entidad_a"]) as s:  # control: el operador sí lo ve, con su dirección
        assert s.repo("ingesta").obtener("registro_ayuda", registro)["direccion"] == DIRECCION
        assert {f["id"] for f in s.repo("ingesta").listar("registro_ayuda")} == (
            de_la_entidad(semilla, "registro_ayuda", ids.org_a) | {registro})

    with entorno.sesion(actores[quien]) as s:
        repo = s.repo("ingesta")
        assert repo.listar("registro_ayuda", incluir_anuladas=True) == []
        assert repo.listar("registro_ayuda", filtros={"beneficiario_id": ids.juan}, incluir_anuladas=True) == []
        assert repo.obtener("registro_ayuda", registro) is None
        with pytest.raises(NoEncontrado):
            repo.actualizar("registro_ayuda", registro, {"direccion": "Otra (FICTICIA)"})
    h = cabeceras(actores[quien])
    assert api.get("/api/ingesta/registros-ayuda", headers=h).json()["total"] == 0
    assert api.get(f"/api/ingesta/registros-ayuda/{registro}", headers=h).status_code == 404

    if entorno.backend == "postgres":
        with db.transaccion(actores[quien], pool=entorno.base.pool) as conn:
            assert conn.execute("SELECT direccion FROM traza.registro_ayuda").fetchall() == []
            assert conn.execute(
                "UPDATE traza.registro_ayuda SET direccion = 'Otra (FICTICIA)' WHERE id = %s RETURNING id", (registro,)
            ).fetchall() == []
    with entorno.sesion(actores["entidad_a"]) as s:
        assert s.repo("ingesta").obtener("registro_ayuda", registro)["direccion"] == DIRECCION


def test_matriz_la_ciudadania_no_lee_ninguna_fila(entorno, api, actores):
    """Ciudadanía: sin sesión ni rol de base no hay un solo dato personal ni de la operación."""
    with entorno.sesion(Claims()) as s:
        for t in esquema.TABLAS.values():
            if t.nombre in PUBLICAS:
                continue  # datos públicos con fuente, sin organización ni columnas personales (ADR 0016)
            assert s.repo(t.modulo).listar(t.nombre, incluir_anuladas=True) == [], t.nombre
    rutas = [*rutas_de(api.app, "listar").values(), *rutas_de(api.app, "obtener").values()]
    assert len(rutas) >= 20
    for ruta in rutas:
        assert api.get(ruta.replace("{id}", str(uuid.uuid4()))).status_code == 401, ruta
    assert api.get("/api/auditoria/eventos").status_code == 401
    if entorno.backend == "postgres":
        for t in esquema.TABLAS.values():
            if t.nombre in PUBLICAS:
                continue
            with pytest.raises(errors.InsufficientPrivilege):
                with db.lectura_publica(pool=entorno.base.pool) as conn:
                    conn.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("traza", t.nombre)))


def test_matriz_jornadas_y_entregas_la_entidad_solo_las_suyas(entorno, actores, ids, semilla):
    a, b = actores["entidad_a"], actores["entidad_b"]
    for tabla in ("jornada", "entrega", "programa"):
        vistas_a, vistas_b = ids_de(entorno, a, "entregas", tabla), ids_de(entorno, b, "entregas", tabla)
        assert vistas_a == de_la_entidad(semilla, tabla, ids.org_a), tabla
        assert vistas_b == de_la_entidad(semilla, tabla, ids.org_b), tabla
        assert vistas_a and vistas_b, f"{tabla}: las dos entidades tienen filas, el cero de la otra no es falta de datos"
        assert not vistas_a & vistas_b, f"{tabla}: ninguna fila la ven las dos entidades"
    assert ids.jornada in ids_de(entorno, a, "entregas", "jornada")
    assert set(ids.entregas.values()) <= ids_de(entorno, a, "entregas", "entrega")
    assert ids.programa_a in ids_de(entorno, a, "entregas", "programa")

    with entorno.sesion(b) as s:
        entregas = s.repo("entregas")
        assert entregas.obtener("jornada", ids.jornada) is None
        assert entregas.obtener("entrega", ids.entregas[ids.juan]) is None
        for tabla in ("jornada", "programa", "entrega"):
            with pytest.raises(Prohibido):
                entregas.insertar(tabla, copia(semilla, tabla, ids.org_a))
        with pytest.raises(NoEncontrado):
            entregas.actualizar("entrega", ids.entregas[ids.juan], {"estado": "confirmada"})
        with pytest.raises(NoEncontrado):
            entregas.actualizar("programa", ids.programa_a, {"nombre": "Cambiado (FICTICIO)"})
        with pytest.raises(NoEncontrado):
            entregas.anular("jornada", ids.jornada, "no me corresponde")
    with entorno.sesion(a) as s:
        assert s.repo("entregas").obtener("entrega", ids.entregas[ids.juan])["estado"] == "asignada"
        assert s.repo("entregas").obtener("jornada", ids.jornada)["anulado_en"] is None


def test_matriz_jornadas_y_entregas_el_entregador_no_crea_ni_asigna(entorno, actores, ids, semilla):
    """El entregador avanza sus entregas; crear jornadas y asignar entregadores es de la entidad."""
    with entorno.sesion(actores["entregador_a"]) as s:
        entregas = s.repo("entregas")
        for tabla in ("jornada", "programa", "entrega"):
            with pytest.raises(Prohibido):
                entregas.insertar(tabla, copia(semilla, tabla, ids.org_a))
        with pytest.raises(Prohibido):
            entregas.actualizar("entrega", ids.entregas[ids.juan], {"entregador_id": None})
        for tabla, pk in (("programa", ids.programa_a), ("jornada", ids.jornada)):
            with pytest.raises((NoEncontrado, Prohibido)):  # no las ve: ni las cambia ni las anula
                entregas.actualizar(tabla, pk, {"nombre": "Cambiado (FICTICIO)"})
            with pytest.raises((NoEncontrado, Prohibido)):
                entregas.anular(tabla, pk, "no me corresponde")


@pytest.mark.parametrize("quien", ["entidad_a", "admin_a", "consulta_a", "entidad_b", "entregador_a", "comerciante_a"])
def test_matriz_cifras_por_zona_las_lee_cualquier_sesion_y_nadie_las_escribe(entorno, actores, ids, quien):
    with entorno.sesion(actores[quien]) as s:
        repo = s.repo("observatorio")
        zonas = repo.listar("zona")
        assert sorted(z["codigo"] for z in zonas) == sorted(ids.zonas)
        nueva = {"codigo": "CALI-999", "ciudad": "Cali", "tamano_celda_m": 500, "geom": zonas[0]["geom"]}
        with pytest.raises(Prohibido):
            repo.insertar("zona", nueva)
        with pytest.raises(Prohibido):
            repo.actualizar("zona", ids.zonas[0], {"ciudad": "Otra"})
        with pytest.raises(Prohibido):
            repo.anular("zona", ids.zonas[0], "prueba")
    with entorno.sesion(Claims()) as s:
        assert s.repo("observatorio").listar("zona") == []


# -------------------------------------------- escribir donde no corresponde (CA-10)

TABLAS_ESCRIBIBLES = (
    "beneficiario", "negocio", "registro_ayuda", "programa", "jornada", "entrega", "usuario_organizacion", "entregador",
)
SOLO_ADMIN_CREA = ("usuario_organizacion", "entregador")


def _casos_de_escritura() -> list:
    """(tabla, quién intenta, quién sí puede, organización donde se intenta), con un id legible."""
    casos = []
    for tabla in TABLAS_ESCRIBIBLES:
        rol = "admin" if tabla in SOLO_ADMIN_CREA else "entidad"
        # Una entidad intenta escribir en la otra, en los dos sentidos.
        casos.append(pytest.param(tabla, f"{rol}_a", f"{rol}_b", "org_b", id=f"{tabla}-{rol}_a-en-org_b"))
        casos.append(pytest.param(tabla, f"{rol}_b", f"{rol}_a", "org_a", id=f"{tabla}-{rol}_b-en-org_a"))
        # Quien no opera o no es el admin no escribe ni en su propia organización.
        for sin_permiso in ("entregador_a", "comerciante_a", "consulta_a"):
            casos.append(pytest.param(tabla, sin_permiso, f"{rol}_a", "org_a", id=f"{tabla}-{sin_permiso}-en-org_a"))
        if tabla in SOLO_ADMIN_CREA:
            casos.append(pytest.param(tabla, "entidad_a", "admin_a", "org_a", id=f"{tabla}-entidad_a-en-org_a"))
    return casos


CASOS_DE_ESCRITURA = _casos_de_escritura()


def preparar_destino(e, actores, ids, semilla, org: str) -> dict[str, Any]:
    """Referencias válidas dentro de `org` para insertar en cualquier tabla. En B crea una jornada propia de la prueba."""
    if org == ids.org_a:
        return {"beneficiario": ids.juan, "programa": ids.programa_a, "jornada": ids.jornada}
    programa = programa_de(semilla, org)
    with e.sesion(actores["entidad_b"]) as s:
        jornada = s.repo("entregas").insertar("jornada", {
            "programa_id": programa, "zona_codigo": ids.zonas[0], "nombre": "Jornada de B (FICTICIA)",
            "fecha": date(2026, 12, 18),
        })
    return {"beneficiario": ids.pedro, "programa": programa, "jornada": jornada["id"]}


def valores_de_insercion(tabla: str, org: str, ref: dict[str, Any]) -> dict[str, Any]:
    """Una fila válida de `tabla` para `org`, con referencias de esa misma organización."""
    nuevo = str(uuid.uuid4())
    por_tabla: dict[str, dict[str, Any]] = {
        "beneficiario": {"seudonimo_documento": os.urandom(32), "version_llave": 1},
        "negocio": {"beneficiario_id": ref["beneficiario"], "nombre": "Local nuevo (FICTICIO)"},
        "registro_ayuda": {"ciudad": "Cali", "tipo_apoyo": "bono de arriendo", "archivo_origen": "matriz.csv"},
        "programa": {
            "nombre": "Programa nuevo (FICTICIO)", "tipo_apoyo": "bono", "periodo_inicio": date(2026, 12, 1),
            "periodo_fin": date(2026, 12, 31),
        },
        "jornada": {
            "programa_id": ref["programa"], "zona_codigo": "CALI-001", "nombre": "Jornada nueva (FICTICIA)",
            "fecha": date(2026, 12, 20),
        },
        "entrega": {"jornada_id": ref["jornada"], "beneficiario_id": ref["beneficiario"], "estado": "programada"},
        "usuario_organizacion": {"usuario_id": nuevo, "rol": "consulta", "nombre_visible": "Veedor nuevo (FICTICIO)"},
        "entregador": {"usuario_id": nuevo},
    }
    return {"organizacion_id": org, **por_tabla[tabla]}


@pytest.mark.parametrize("tabla,quien,puede,destino", CASOS_DE_ESCRITURA)
def test_matriz_escribir_donde_no_corresponde_se_rechaza_y_donde_corresponde_se_acepta(
    entorno, actores, ids, semilla, tabla, quien, puede, destino
):
    """Por el repositorio, en los dos backends. El control (quien sí puede) prueba que la fila era válida."""
    org = getattr(ids, destino)
    modulo = esquema.tabla(tabla).modulo
    ref = preparar_destino(entorno, actores, ids, semilla, org)
    dueno = actores[puede]

    with entorno.sesion(dueno) as s:
        antes = len(s.repo(modulo).listar(tabla, incluir_anuladas=True))
        s.repo(modulo).insertar(tabla, valores_de_insercion(tabla, org, ref))
    with pytest.raises(Prohibido):
        with entorno.sesion(actores[quien]) as s:
            s.repo(modulo).insertar(tabla, valores_de_insercion(tabla, org, ref))
    with entorno.sesion(dueno) as s:
        assert len(s.repo(modulo).listar(tabla, incluir_anuladas=True)) == antes + 1, "el intento no dejó nada"


def insertar_directo(conn, tabla: str, valores: dict[str, Any]) -> None:
    """INSERT sin RETURNING: sin él, la política de lectura no tapa una de escritura floja."""
    columnas = list(valores)
    conn.execute(
        sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            sql.Identifier("traza", tabla),
            sql.SQL(", ").join(sql.Identifier(c) for c in columnas),
            sql.SQL(", ").join(sql.Placeholder() for _ in columnas),
        ),
        [valores[c] for c in columnas],
    )


@pytest.fixture
def entorno_pg(base_pg) -> Entorno:
    nuevo = AlmacenPostgres(pool=base_pg.pool)
    datos.reiniciar(nuevo)
    return Entorno("postgres", nuevo, base_pg)


@pytest.mark.postgres
@pytest.mark.parametrize("tabla,quien,puede,destino", CASOS_DE_ESCRITURA)
def test_matriz_la_base_rechaza_el_insert_directo_donde_no_corresponde(
    entorno_pg, actores, ids, semilla, tabla, quien, puede, destino
):
    """SQL directo con los claims de `quien`: la política de INSERT de la base, sin la capa de repositorio."""
    pool = entorno_pg.base.pool
    org = getattr(ids, destino)
    ref = preparar_destino(entorno_pg, actores, ids, semilla, org)

    def filas() -> int:
        with entorno_pg.base.admin() as admin:
            return admin.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("traza", tabla))).fetchone()[0]

    with db.transaccion(actores[puede], pool=pool) as conn:  # control: la misma fila, por quien sí puede
        insertar_directo(conn, tabla, valores_de_insercion(tabla, org, ref))
    despues_del_control = filas()
    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(actores[quien], pool=pool) as conn:
            insertar_directo(conn, tabla, valores_de_insercion(tabla, org, ref))
    assert filas() == despues_del_control


@pytest.mark.parametrize("quien", ["admin_a", "entidad_a", "consulta_a", "entregador_a", "comerciante_a", "admin_b"])
def test_matriz_nadie_crea_ni_modifica_organizaciones_desde_la_aplicacion(entorno, actores, ids, quien):
    claims = actores[quien]
    propia = str(claims.organizacion_id)
    with entorno.sesion(claims) as s:
        repo = s.repo("identidad")
        with pytest.raises(Prohibido):
            repo.insertar("organizacion", {"nombre": "Otra organización (FICTICIA)", "tipo": "alcaldia"})
        if repo.obtener("organizacion", propia) is not None:
            with pytest.raises(Prohibido):
                repo.actualizar("organizacion", propia, {"nombre": "Renombrada"})
            with pytest.raises(Prohibido):
                repo.anular("organizacion", propia, "prueba")
    if entorno.backend == "postgres":
        with pytest.raises(errors.InsufficientPrivilege):
            with db.transaccion(claims, pool=entorno.base.pool) as conn:
                conn.execute("INSERT INTO traza.organizacion (nombre, tipo) VALUES ('Otra (FICTICIA)', 'alcaldia')")
        with db.transaccion(claims, pool=entorno.base.pool) as conn:
            cambiadas = conn.execute(
                "UPDATE traza.organizacion SET nombre = 'Renombrada' WHERE id = %s RETURNING id", (propia,)).fetchall()
        assert cambiadas == []
    with entorno.sesion(actores["admin_a"]) as s:
        assert s.repo("identidad").obtener("organizacion", ids.org_a)["nombre"] != "Renombrada"


def test_matriz_un_admin_no_modifica_ni_anula_usuarios_de_otra_entidad(entorno, actores, ids):
    """El admin de A no puede cambiar el rol de un usuario de B ni anular su membresía."""
    with entorno.sesion(actores["admin_b"]) as s:
        usuarios_b = s.repo("identidad").listar("usuario_organizacion")
    assert usuarios_b, "B tiene usuarios"
    objetivo = usuarios_b[0]
    with entorno.sesion(actores["admin_a"]) as s:
        repo = s.repo("identidad")
        for u in usuarios_b:
            assert repo.obtener("usuario_organizacion", u["id"]) is None
        with pytest.raises(NoEncontrado):
            repo.actualizar("usuario_organizacion", objetivo["id"], {"rol": "consulta"})
        with pytest.raises(NoEncontrado):
            repo.anular("usuario_organizacion", objetivo["id"], "no me corresponde")
    with entorno.sesion(actores["admin_b"]) as s:
        despues = s.repo("identidad").obtener("usuario_organizacion", objetivo["id"])
    assert (despues["rol"], despues["anulado_en"]) == (objetivo["rol"], None)
    if entorno.backend == "postgres":
        with db.transaccion(actores["admin_a"], pool=entorno.base.pool) as conn:
            assert conn.execute(
                "UPDATE traza.usuario_organizacion SET rol = 'consulta' WHERE id = %s RETURNING id", (objetivo["id"],)
            ).fetchall() == []


# ------------------------- referencias a registros de otra entidad (CL-5, CA-2)

def _por_repo(actor: str, modulo: str, tabla: str, valores: Callable[[Any, str], dict]):
    def accion(e, actores, ids, referencia: str) -> None:
        with e.sesion(actores[actor]) as s:
            s.repo(modulo).insertar(tabla, valores(ids, referencia))

    return accion


def _asignar_entrega(e, actores, ids, referencia: str) -> None:
    with e.sesion(actores["entidad_a"]) as s:
        s.repo("entregas").actualizar("entrega", ids.entregas[ids.marta], {"entregador_id": referencia})


# nombre -> (qué intenta la entidad A con una referencia, cómo se consigue el id ajeno de la entidad B)
REFERENCIAS = {
    "negocio.beneficiario_id": (
        _por_repo("entidad_a", "registro", "negocio", lambda ids, r: {"beneficiario_id": r, "nombre": "Local (FICTICIO)"}),
        lambda e, a, ids, sem: ids.pedro),
    "entrega.beneficiario_id": (
        _por_repo("entidad_a", "entregas", "entrega",
                  lambda ids, r: {"jornada_id": ids.jornada, "beneficiario_id": r, "estado": "programada"}),
        lambda e, a, ids, sem: ids.pedro),
    "entrega.entregador_id": (_asignar_entrega, lambda e, a, ids, sem: entregador_de_b(e, a, ids)[1]),
    "jornada.programa_id": (
        _por_repo("entidad_a", "entregas", "jornada", lambda ids, r: {
            "programa_id": r, "zona_codigo": ids.zonas[0], "nombre": "Jornada (FICTICIA)", "fecha": date(2026, 12, 20)}),
        lambda e, a, ids, sem: programa_de(sem, ids.org_b)),
    "registro_ayuda.beneficiario_id": (
        _por_repo("entidad_a", "ingesta", "registro_ayuda", lambda ids, r: {
            "beneficiario_id": r, "ciudad": "Cali", "tipo_apoyo": "bono", "archivo_origen": "matriz.csv"}),
        lambda e, a, ids, sem: ids.pedro),
    "registro_ayuda.negocio_id": (
        _por_repo("entidad_a", "ingesta", "registro_ayuda", lambda ids, r: {
            "negocio_id": r, "ciudad": "Cali", "tipo_apoyo": "bono", "archivo_origen": "matriz.csv"}),
        lambda e, a, ids, sem: ids.negocios[ids.pedro]),
}


@pytest.mark.parametrize("referencia", REFERENCIAS)
def test_cl5_una_referencia_inexistente_es_un_conflicto(entorno, actores, ids, referencia):
    """Control de las pruebas siguientes: referirse a algo que no existe es un conflicto, en los dos backends."""
    accion, _ = REFERENCIAS[referencia]
    assert intento(lambda: accion(entorno, actores, ids, str(uuid.uuid4()))).startswith("Conflicto")


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "defecto: las referencias entre organizaciones no se validan. Una entidad que pone de referencia un "
    "registro de otra recibe OK, y con un id inexistente recibe Conflicto: es un oráculo de existencia de "
    "registros ajenos (CL-5) y deja datos de A apuntando a B. Falta exigir la misma organización: llaves "
    "foráneas compuestas (id, organizacion_id) o comprobación en el WITH CHECK de negocio, entrega, jornada "
    "y registro_ayuda (migraciones de registro, entregas e ingesta, de otros carriles) y, en JSON, "
    "AlmacenJson._comprobar_referencias."))
@pytest.mark.parametrize("referencia", REFERENCIAS)
def test_cl5_una_referencia_a_un_registro_ajeno_da_la_misma_respuesta_que_a_uno_inexistente(
    entorno, actores, ids, semilla, referencia
):
    accion, ajena = REFERENCIAS[referencia]
    id_ajeno = ajena(entorno, actores, ids, semilla)
    con_ajeno = intento(lambda: accion(entorno, actores, ids, id_ajeno))
    con_inexistente = intento(lambda: accion(entorno, actores, ids, str(uuid.uuid4())))
    assert con_ajeno == con_inexistente


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "defecto: una entrega de A se puede asignar al entregador de B, y ese entregador la lista. Falta la "
    "misma exigencia de organización en entrega.entregador_id (ver la prueba de referencias ajenas)."))
def test_ca3_el_entregador_de_otra_entidad_no_recibe_entregas_ajenas(entorno, actores, ids):
    claims_b, entregador_b = entregador_de_b(entorno, actores, ids)
    intento(lambda: _asignar_entrega(entorno, actores, ids, entregador_b))
    with entorno.sesion(claims_b) as s:
        assert s.repo("entregas").listar("entrega", incluir_anuladas=True) == []


def _membresia_ajena(e, actores, ids) -> None:
    with e.sesion(actores["admin_a"]) as s:
        s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": ANALISTA_B, "organizacion_id": ids.org_a, "rol": "consulta",
            "nombre_visible": "Analista de B repetido (FICTICIO)",
        })


def _entra(api: TestClient, usuario: str) -> int:
    return api.post("/api/identidad/sesion", json=ingreso(usuario)).status_code


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "defecto: el administrador de A puede insertar una membresía para un usuario que ya es de B. "
    "traza.acceso_membresia exige exactamente una membresía activa por usuario, así que ese usuario pierde "
    "el acceso (en PostgreSQL acceso_membresia pasa de 1 a 0 filas; en JSON el inicio de sesión pasa de 200 "
    "a 401). Falta un índice único parcial sobre usuario_id donde anulado_en IS NULL en usuario_organizacion "
    "(migración de identidad) y la misma comprobación en JSON."))
def test_ca2_un_admin_no_le_quita_el_acceso_a_un_usuario_de_otra_entidad(entorno, api, actores, ids, cuentas_listas):
    assert _entra(api, ANALISTA_B) == 200, "control: el analista de B entra antes del intento"
    resultado = intento(lambda: _membresia_ajena(entorno, actores, ids))
    assert resultado != "OK", "una membresía para un usuario de otra entidad no debería aceptarse"
    assert _entra(api, ANALISTA_B) == 200, "el analista de B sigue entrando"


# ============================================== QR del comerciante (CA-18)

# La API no lista el QR, porque sus rutas de QR son la simulación del contrato y no leen la tabla;
# se prueba por el repositorio y, en PostgreSQL, por SQL directo con los claims de cada uno
def fila_de_qr(org: str, beneficiario: str) -> dict[str, Any]:
    """Una fila de QR válida para insertar: huella del código y código cifrado atado a su fila."""
    codigo, fila_id = qr.nuevo_codigo(), str(uuid.uuid4())
    huella, version = qr.huella(codigo)
    return {
        "id": fila_id, "organizacion_id": org, "beneficiario_id": beneficiario,
        "codigo_hmac": base64.b64encode(huella).decode(), "version_llave": version,
        "codigo_cifrado": base64.b64encode(qr.cifrar_codigo(codigo, fila_id)).decode(),
    }


def fila_de_qr_para_sql(org: str, beneficiario: str) -> dict[str, Any]:
    """La misma fila con las columnas bytea como bytes, para el INSERT directo."""
    fila = fila_de_qr(org, beneficiario)
    return {**fila, "codigo_hmac": base64.b64decode(fila["codigo_hmac"]), "codigo_cifrado": base64.b64decode(fila["codigo_cifrado"])}


def sin_acceso_al_qr(actores, ids) -> dict[str, Claims]:
    """Quien no es el comerciante dueño: operadores, consulta y entregadores de las dos entidades, y la ciudadanía."""
    return {
        **{n: actores[n] for n in ("entidad_a", "admin_a", "consulta_a", "entidad_b", "admin_b", "entregador_a", "entregador_b")},
        "consulta_b": Claims(uuid.uuid4(), UUID(ids.org_b), "consulta"),
        "ciudadania": Claims(),
    }


def con_sesion(sin_acceso: dict[str, Claims]) -> dict[str, Claims]:
    """Lo mismo, sin la ciudadanía: para el SQL directo, que exige un rol de base."""
    return {nombre: claims for nombre, claims in sin_acceso.items() if claims.rol is not None}


def insertar_qr(e, claims: Claims, org: str, beneficiario: str) -> dict:
    with e.sesion(claims) as s:
        return s.repo("registro").insertar("identificador_qr", fila_de_qr(org, beneficiario))


def test_matriz_qr_solo_lo_ve_el_comerciante_dueno(entorno, actores, ids):
    """Fila QR (CA-18): cada comerciante ve solo el suyo; entidad, consulta, entregador y ciudadanía ven cero filas."""
    c1, c2 = actores["comerciante_a"], segundo_comerciante(entorno, actores, ids)
    _, qr1 = emitir(entorno.almacen, c1, ids.juan, ids.org_a)
    _, qr2 = emitir(entorno.almacen, c2, ids.marta, ids.org_a)
    for dueno, propio, ajeno, beneficiario in ((c1, qr1, qr2, ids.juan), (c2, qr2, qr1, ids.marta)):
        with entorno.sesion(dueno) as s:
            repo = s.repo("registro")
            filas = repo.listar("identificador_qr", incluir_anuladas=True)
            assert propio in {f["id"] for f in filas}, "control: el dueño ve su QR"
            assert {f["beneficiario_id"] for f in filas} == {beneficiario}, "solo los de su beneficiario"
            assert repo.obtener("identificador_qr", ajeno) is None
            assert repo.listar("identificador_qr", filtros={"id": ajeno}, incluir_anuladas=True) == []
    sin_acceso = sin_acceso_al_qr(actores, ids)
    for nombre, claims in sin_acceso.items():
        with entorno.sesion(claims) as s:
            repo = s.repo("registro")
            assert repo.listar("identificador_qr", incluir_anuladas=True) == [], nombre
            assert repo.listar("identificador_qr", filtros={"beneficiario_id": ids.juan}, incluir_anuladas=True) == [], nombre
            assert repo.obtener("identificador_qr", qr1) is None and repo.obtener("identificador_qr", qr2) is None, nombre
    if entorno.backend == "postgres":
        with entorno.base.admin() as conn:
            assert conn.execute("SELECT count(*) FROM traza.identificador_qr WHERE anulado_en IS NULL").fetchone()[0] >= 2
        for nombre, claims in con_sesion(sin_acceso).items():
            with db.transaccion(claims, pool=entorno.base.pool) as conn:
                assert conn.execute("SELECT count(*) AS n FROM traza.identificador_qr").fetchone()["n"] == 0, nombre
        with pytest.raises(errors.InsufficientPrivilege):
            with db.lectura_publica(pool=entorno.base.pool) as conn:
                conn.execute("SELECT count(*) FROM traza.identificador_qr")


def test_matriz_qr_solo_su_comerciante_lo_crea_y_solo_para_su_beneficiario(entorno, actores, ids):
    """Fila QR (CA-18): nadie crea el QR de otro. Marta no tiene QR vigente, así que el rechazo es de la política."""
    c1, c2 = actores["comerciante_a"], segundo_comerciante(entorno, actores, ids)
    propios_de_c1 = ids_de(entorno, c1, "registro", "identificador_qr")
    assert propios_de_c1, "control: Juan ya tiene su QR en la semilla"
    assert ids_de(entorno, c2, "registro", "identificador_qr") == set(), "Marta no tiene QR: el hueco está libre"

    for nombre, claims in {**sin_acceso_al_qr(actores, ids), "otro_comerciante": c1}.items():
        assert intento(lambda: insertar_qr(entorno, claims, ids.org_a, ids.marta)).startswith("Prohibido"), nombre
    # El suyo, pero en la organización de otra entidad; y el de otro beneficiario de su propia entidad.
    assert intento(lambda: insertar_qr(entorno, c2, ids.org_b, ids.marta)).startswith("Prohibido")
    assert intento(lambda: insertar_qr(entorno, c2, ids.org_a, ids.juan)).startswith("Prohibido")
    assert ids_de(entorno, c2, "registro", "identificador_qr") == set(), "los intentos no dejaron nada"
    assert ids_de(entorno, c1, "registro", "identificador_qr") == propios_de_c1

    propia = insertar_qr(entorno, c2, ids.org_a, ids.marta)  # control: la misma fila, por quien sí puede
    assert ids_de(entorno, c2, "registro", "identificador_qr") == {propia["id"]}


@pytest.mark.postgres
def test_matriz_qr_la_base_rechaza_el_insert_directo_que_no_corresponde(entorno_pg, actores, ids):
    """SQL directo con los claims de cada uno: la política de INSERT de la base, sin la capa de repositorio."""
    pool = entorno_pg.base.pool
    c1, c2 = actores["comerciante_a"], segundo_comerciante(entorno_pg, actores, ids)

    def filas() -> int:
        with entorno_pg.base.admin() as admin:
            return admin.execute("SELECT count(*) FROM traza.identificador_qr").fetchone()[0]

    def insertar(claims: Claims, org: str, beneficiario: str) -> None:
        with db.transaccion(claims, pool=pool) as conn:
            insertar_directo(conn, "identificador_qr", fila_de_qr_para_sql(org, beneficiario))

    rechazo = "InsufficientPrivilege"
    antes = filas()
    for nombre, claims in {**con_sesion(sin_acceso_al_qr(actores, ids)), "otro_comerciante": c1}.items():
        assert intento(lambda: insertar(claims, ids.org_a, ids.marta)).startswith(rechazo), nombre
    assert intento(lambda: insertar(c2, ids.org_b, ids.marta)).startswith(rechazo)
    assert intento(lambda: insertar(c2, ids.org_a, ids.juan)).startswith(rechazo)
    assert intento(lambda: insertar(Claims(), ids.org_a, ids.marta)).startswith(rechazo), "sin sesión"
    assert filas() == antes, "los intentos no dejaron nada"
    insertar(c2, ids.org_a, ids.marta)  # control: la misma fila, por quien sí puede
    assert filas() == antes + 1


def test_matriz_qr_nadie_revoca_el_de_otro(entorno, actores, ids):
    """Fila QR (CA-18): quien no es el dueño no lo ve y por eso no lo revoca, con la misma respuesta que ante uno inexistente."""
    c1, c2 = actores["comerciante_a"], segundo_comerciante(entorno, actores, ids)
    _, qr1 = emitir(entorno.almacen, c1, ids.juan, ids.org_a)
    _, qr2 = emitir(entorno.almacen, c2, ids.marta, ids.org_a)
    inexistente = str(uuid.uuid4())

    for nombre, claims in {**sin_acceso_al_qr(actores, ids), "otro_comerciante": c2}.items():
        with entorno.sesion(claims) as s:
            repo = s.repo("registro")
            if claims.usuario_id is None:  # sin sesión, anular ni empieza
                with pytest.raises(Prohibido):
                    repo.anular("identificador_qr", qr1, "prueba")
                continue
            mensajes = []
            for objetivo in (qr1, inexistente):
                with pytest.raises(NoEncontrado) as error:
                    repo.anular("identificador_qr", objetivo, "prueba")
                mensajes.append(str(error.value).replace(objetivo, "ID"))
            assert mensajes[0] == mensajes[1], nombre
    for dueno, propio in ((c1, qr1), (c2, qr2)):
        with entorno.sesion(dueno) as s:
            assert s.repo("registro").obtener("identificador_qr", propio)["anulado_en"] is None, "sigue vigente"

    with entorno.sesion(c1) as s:  # control: su dueño sí lo revoca, a su nombre, y no lo revive
        revocado = s.repo("registro").anular("identificador_qr", qr1, "lo perdí")
        assert revocado["anulado_por"] == str(c1.usuario_id) and revocado["anulado_motivo"] == "lo perdí"
        with pytest.raises(ValorInvalido):
            s.repo("registro").actualizar("identificador_qr", qr1, {"anulado_en": None})
        with pytest.raises(RegistroAnulado):
            s.repo("registro").anular("identificador_qr", qr1, "otra vez")
    with entorno.sesion(c2) as s:
        assert s.repo("registro").obtener("identificador_qr", qr2)["anulado_en"] is None


@pytest.mark.postgres
def test_matriz_qr_la_base_no_deja_revocar_el_de_otro(entorno_pg, actores, ids):
    """UPDATE directo con los claims de cada uno: la política de la base devuelve cero filas, y el dueño sí lo revoca."""
    pool = entorno_pg.base.pool
    c1, c2 = actores["comerciante_a"], segundo_comerciante(entorno_pg, actores, ids)
    _, qr1 = emitir(entorno_pg.almacen, c1, ids.juan, ids.org_a)
    revocar = (
        "UPDATE traza.identificador_qr SET anulado_en = now(), anulado_por = %s, anulado_motivo = 'prueba'"
        " WHERE id = %s RETURNING id"
    )
    for nombre, claims in {**con_sesion(sin_acceso_al_qr(actores, ids)), "otro_comerciante": c2}.items():
        with db.transaccion(claims, pool=pool) as conn:
            assert conn.execute(revocar, (str(claims.usuario_id), qr1)).fetchall() == [], nombre
    with entorno_pg.base.admin() as conn:
        assert conn.execute("SELECT anulado_en FROM traza.identificador_qr WHERE id = %s", (qr1,)).fetchone()[0] is None
    with db.transaccion(c1, pool=pool) as conn:  # control: la misma sentencia, por su dueño y a su nombre
        assert len(conn.execute(revocar, (str(c1.usuario_id), qr1)).fetchall()) == 1


# ====================== toma de un registro ciudadano (matriz, fila del registro del comerciante)

# En la semilla, la Fundación (entidad B) tomó el registro ciudadano 1 y la Alcaldía (entidad A) no tomó
# ninguno. La toma es de la entidad; los datos del beneficiario tomado se prueban en la fila de datos
# personales (test_matriz_datos_personales_la_entidad_solo_ve_y_escribe_su_padron)
def consulta_de_b(ids) -> Claims:
    return Claims(uuid.uuid4(), UUID(ids.org_b), "consulta")


def sin_acceso_a_la_toma(actores, ids) -> dict[str, Claims]:
    """Quien no ve la toma de la Fundación: la otra entidad, el comerciante, el entregador (también el de la
    Fundación), la persona tomada (su cuenta ya es de la Fundación) y la ciudadanía."""
    return {
        **{n: actores[n] for n in ("entidad_a", "admin_a", "consulta_a", "comerciante_a", "entregador_a", "entregador_b")},
        "persona_tomada": Claims(UUID(uid("usuario/ciudadano1")), UUID(ids.org_b), "comerciante"),
        "ciudadania": Claims(),
    }


def test_matriz_toma_la_ve_solo_la_entidad_que_la_hizo(entorno, api, actores, ids):
    quienes_la_ven = {"entidad_b": actores["entidad_b"], "admin_b": actores["admin_b"], "consulta_b": consulta_de_b(ids)}
    for nombre, claims in quienes_la_ven.items():  # control: la Fundación ve su toma, también quien solo consulta
        with entorno.sesion(claims) as s:
            assert [t["id"] for t in s.repo("identidad").listar("toma_registro")] == [ids.toma_fundacion], nombre
            assert s.repo("identidad").obtener("toma_registro", ids.toma_fundacion)["beneficiario_id"] == ids.ciudadano1
        assert api.get("/api/identidad/tomas", headers=cabeceras(claims)).json()["total"] == 1, nombre

    sin_acceso = sin_acceso_a_la_toma(actores, ids)
    for nombre, claims in sin_acceso.items():
        with entorno.sesion(claims) as s:
            repo = s.repo("identidad")
            assert repo.listar("toma_registro", incluir_anuladas=True) == [], nombre
            assert repo.listar("toma_registro", filtros={"beneficiario_id": ids.ciudadano1}, incluir_anuladas=True) == [], nombre
            assert repo.obtener("toma_registro", ids.toma_fundacion) is None, nombre
        if claims.rol is not None:
            h = cabeceras(claims)
            assert api.get("/api/identidad/tomas", headers=h).json()["total"] == 0, nombre
            assert api.get(f"/api/identidad/tomas/{ids.toma_fundacion}", headers=h).status_code == 404, nombre
    if entorno.backend == "postgres":
        for nombre, claims in {**quienes_la_ven, **con_sesion(sin_acceso)}.items():
            with db.transaccion(claims, pool=entorno.base.pool) as conn:
                cuenta = conn.execute("SELECT count(*) AS n FROM traza.toma_registro").fetchone()["n"]
            assert cuenta == (1 if nombre in quienes_la_ven else 0), nombre


def valores_de_toma(autor: Claims, beneficiario: str, org: str, **cambios: Any) -> dict[str, Any]:
    return {
        "organizacion_id": org, "beneficiario_id": beneficiario, "tomado_por": str(autor.usuario_id or uuid.uuid4()),
        "motivo": "Figura en nuestro archivo (FICTICIO)", **cambios,
    }


def insertar_toma(e, claims: Claims, valores: dict[str, Any]) -> dict:
    with e.sesion(claims) as s:
        return s.repo("identidad").insertar("toma_registro", valores)


def test_matriz_toma_solo_la_hace_quien_opera_su_entidad_a_su_nombre_sobre_un_registro_ciudadano(entorno, actores, ids):
    """Consulta no toma; nadie toma a nombre de otra persona ni de otra entidad; sobre lo que no es un registro
    ciudadano (del padrón propio, de otra entidad o inexistente) no deja nada, y con la misma respuesta."""
    a, b = actores["entidad_a"], actores["entidad_b"]
    sin_poder = {**{n: actores[n] for n in ("consulta_a", "entregador_a", "comerciante_a")}, "ciudadania": Claims()}
    for nombre, claims in sin_poder.items():
        assert intento(lambda: insertar_toma(entorno, claims, valores_de_toma(claims, ids.ciudadano2, ids.org_a))
                       ).startswith("Prohibido"), nombre
    otra_persona = valores_de_toma(a, ids.ciudadano2, ids.org_a, tomado_por=str(actores["admin_a"].usuario_id))
    otra_entidad = valores_de_toma(a, ids.ciudadano2, ids.org_b)
    assert intento(lambda: insertar_toma(entorno, a, otra_persona)).startswith("Prohibido")
    assert intento(lambda: insertar_toma(entorno, a, otra_entidad)).startswith("Prohibido")
    # Su propio padrón, el de otra entidad y uno que no existe: la misma respuesta, sin decir cuál es cuál.
    respuestas = {
        intento(lambda: insertar_toma(entorno, a, valores_de_toma(a, objetivo, ids.org_a)))
        for objetivo in (ids.juan, ids.pedro, str(uuid.uuid4()))
    }
    assert len(respuestas) == 1 and next(iter(respuestas)).startswith("Prohibido"), respuestas

    assert ids_de(entorno, a, "identidad", "toma_registro") == set(), "los intentos no dejaron nada"
    assert ids_de(entorno, b, "identidad", "toma_registro") == {ids.toma_fundacion}
    toma = insertar_toma(entorno, a, valores_de_toma(a, ids.ciudadano2, ids.org_a))  # control: por quien sí puede
    assert toma["tomado_por"] == str(a.usuario_id) and toma["organizacion_id"] == ids.org_a
    assert ids_de(entorno, a, "identidad", "toma_registro") == {toma["id"]}
    assert ids_de(entorno, b, "identidad", "toma_registro") == {ids.toma_fundacion}, "la toma de A no es de B"


@pytest.mark.postgres
def test_matriz_toma_la_base_rechaza_el_insert_directo_que_no_corresponde(entorno_pg, actores, ids):
    """SQL directo con los claims de cada uno: la política de INSERT de la base, sin la capa de repositorio."""
    pool = entorno_pg.base.pool
    a = actores["entidad_a"]

    def filas() -> int:
        with entorno_pg.base.admin() as admin:
            return admin.execute("SELECT count(*) FROM traza.toma_registro").fetchone()[0]

    def insertar(claims: Claims, valores: dict[str, Any]) -> None:
        with db.transaccion(claims, pool=pool) as conn:
            insertar_directo(conn, "toma_registro", valores)

    rechazo = "InsufficientPrivilege"
    antes = filas()
    for nombre in ("consulta_a", "entregador_a", "comerciante_a"):
        claims = actores[nombre]
        assert intento(lambda: insertar(claims, valores_de_toma(claims, ids.ciudadano2, ids.org_a))).startswith(rechazo), nombre
    intentos = {
        "a nombre de otra persona": valores_de_toma(a, ids.ciudadano2, ids.org_a, tomado_por=str(actores["admin_a"].usuario_id)),
        "a nombre de otra entidad": valores_de_toma(a, ids.ciudadano2, ids.org_b),
        "sobre su propio padrón": valores_de_toma(a, ids.juan, ids.org_a),
        "sobre el padrón de otra entidad": valores_de_toma(a, ids.pedro, ids.org_a),
        "sobre un registro inexistente": valores_de_toma(a, str(uuid.uuid4()), ids.org_a),
    }
    for nombre, valores in intentos.items():
        assert intento(lambda: insertar(a, valores)).startswith(rechazo), nombre
    sin_sesion = valores_de_toma(Claims(), ids.ciudadano2, ids.org_a)
    assert intento(lambda: insertar(Claims(), sin_sesion)).startswith(rechazo), "sin sesión"
    assert filas() == antes, "los intentos no dejaron nada"
    insertar(a, valores_de_toma(a, ids.ciudadano2, ids.org_a))  # control: la misma fila, por quien sí puede
    assert filas() == antes + 1


def test_matriz_toma_solo_la_anula_quien_opera_la_entidad_que_la_hizo(entorno, actores, ids):
    """Una entidad no ve ni anula la toma de otra, con la misma respuesta que ante una inexistente; consulta la ve
    pero no la anula; ni siquiera la entidad dueña cambia lo que la toma dijo (a quién, quién y por qué)."""
    inexistente = str(uuid.uuid4())
    for nombre, claims in sin_acceso_a_la_toma(actores, ids).items():
        with entorno.sesion(claims) as s:
            repo = s.repo("identidad")
            if claims.usuario_id is None:  # sin sesión, anular ni empieza
                with pytest.raises(Prohibido):
                    repo.anular("toma_registro", ids.toma_fundacion, "prueba")
                continue
            mensajes = []
            for objetivo in (ids.toma_fundacion, inexistente):
                with pytest.raises(NoEncontrado) as error:
                    repo.anular("toma_registro", objetivo, "prueba")
                mensajes.append(str(error.value).replace(objetivo, "ID"))
            assert mensajes[0] == mensajes[1], nombre
    with entorno.sesion(consulta_de_b(ids)) as s:  # la ve, pero leer no es operar
        with pytest.raises(Prohibido):
            s.repo("identidad").anular("toma_registro", ids.toma_fundacion, "prueba")

    duena = actores["entidad_b"]
    with entorno.sesion(duena) as s:
        repo = s.repo("identidad")
        antes = repo.obtener("toma_registro", ids.toma_fundacion)
        assert antes["anulado_en"] is None, "los intentos no la tocaron"
        for columna, valor in (("motivo", "otro motivo"), ("tomado_por", str(uuid.uuid4())), ("beneficiario_id", ids.ciudadano2)):
            with pytest.raises(ValorInvalido):
                repo.actualizar("toma_registro", ids.toma_fundacion, {columna: valor})
        anulada = repo.anular("toma_registro", ids.toma_fundacion, "ya no hace falta (FICTICIO)")  # control
        assert anulada["anulado_por"] == str(duena.usuario_id) and anulada["anulado_motivo"] == "ya no hace falta (FICTICIO)"
        assert {k: v for k, v in anulada.items() if not k.startswith("anulado")} == {
            k: v for k, v in antes.items() if not k.startswith("anulado")}, "anular no edita ni borra la toma"
        assert repo.obtener("beneficiario", ids.ciudadano1) is None, "anulada la toma, el registro vuelve a la reserva"


@pytest.mark.postgres
def test_matriz_toma_la_base_no_deja_anular_la_de_otra_entidad_ni_editarla(entorno_pg, actores, ids):
    """UPDATE directo con los claims de cada uno: cero filas para quien no opera la entidad dueña, y la dueña no
    edita la toma ni la anula a nombre de otra persona."""
    pool = entorno_pg.base.pool
    anular = (
        "UPDATE traza.toma_registro SET anulado_en = now(), anulado_por = %s, anulado_motivo = 'prueba'"
        " WHERE id = %s RETURNING id"
    )
    ajenos = {**con_sesion(sin_acceso_a_la_toma(actores, ids)), "consulta_b": consulta_de_b(ids)}
    for nombre, claims in ajenos.items():
        with db.transaccion(claims, pool=pool) as conn:
            assert conn.execute(anular, (str(claims.usuario_id), ids.toma_fundacion)).fetchall() == [], nombre
    duena = actores["entidad_b"]
    ediciones = (
        ("UPDATE traza.toma_registro SET motivo = %s WHERE id = %s", "otro motivo"),
        ("UPDATE traza.toma_registro SET tomado_por = %s WHERE id = %s", str(uuid.uuid4())),
        ("UPDATE traza.toma_registro SET beneficiario_id = %s WHERE id = %s", ids.ciudadano2),
    )
    for sentencia, valor in ediciones:
        with pytest.raises(errors.InsufficientPrivilege):
            with db.transaccion(duena, pool=pool) as conn:
                conn.execute(sentencia, (valor, ids.toma_fundacion))
    with pytest.raises(errors.InsufficientPrivilege):  # anular a nombre de otra persona
        with db.transaccion(duena, pool=pool) as conn:
            conn.execute(anular, (str(uuid.uuid4()), ids.toma_fundacion))
    with entorno_pg.base.admin() as conn:
        assert conn.execute("SELECT anulado_en FROM traza.toma_registro WHERE id = %s", (ids.toma_fundacion,)).fetchone()[0] is None
    with db.transaccion(duena, pool=pool) as conn:  # control: la misma sentencia, por su dueña y a su nombre
        assert len(conn.execute(anular, (str(duena.usuario_id), ids.toma_fundacion)).fetchall()) == 1


# ======================== aviso de tratamiento, su aceptación y las concesiones (CA-19, CA-26)

AVISO = "v1-mvp-ficticio"


def _fila_de_aviso(version: str, texto: str) -> dict[str, Any]:
    import hashlib

    return {
        "version": version, "texto": texto,
        "hash_contenido": base64.b64encode(hashlib.sha256(texto.encode("utf-8")).digest()).decode(),
        "vigente_desde": "2026-12-12T12:00:00+00:00",
    }


def test_matriz_aviso_toda_sesion_lee_las_versiones_y_la_ciudadania_ninguna(entorno, actores):
    for nombre, claims in actores.items():
        with entorno.sesion(claims) as s:
            assert [f["version"] for f in s.repo("identidad").listar("aviso_tratamiento")] == [AVISO], nombre
    with entorno.sesion(Claims()) as s:
        assert s.repo("identidad").listar("aviso_tratamiento", incluir_anuladas=True) == []


def test_matriz_aviso_nadie_publica_ni_cambia_una_version_desde_la_aplicacion(entorno, actores):
    with entorno.sesion(actores["admin_a"]) as s:
        antes = s.repo("identidad").listar("aviso_tratamiento", incluir_anuladas=True)
    for nombre in ("admin_a", "entidad_a", "consulta_a", "entregador_a", "comerciante_a", "admin_b"):
        with pytest.raises((Prohibido, ValorInvalido)):
            with entorno.sesion(actores[nombre]) as s:
                s.repo("identidad").insertar("aviso_tratamiento", _fila_de_aviso("v9-intruso", "Texto del intruso"))
        for cambio in ({"texto": "Otro texto"}, {"vigente_desde": "2027-01-01T00:00:00+00:00"}):
            with pytest.raises((Prohibido, ValorInvalido, NoEncontrado)):
                with entorno.sesion(actores[nombre]) as s:
                    s.repo("identidad").actualizar("aviso_tratamiento", AVISO, cambio)
        with pytest.raises((Prohibido, ValorInvalido, NoEncontrado)):
            with entorno.sesion(actores[nombre]) as s:
                s.repo("identidad").anular("aviso_tratamiento", AVISO, "prueba")
    with entorno.sesion(actores["admin_a"]) as s:
        assert s.repo("identidad").listar("aviso_tratamiento", incluir_anuladas=True) == antes


def test_matriz_aceptacion_la_ve_quien_ve_al_beneficiario_y_nadie_mas(entorno, actores, ids, semilla):
    vistas_a = ids_de(entorno, actores["entidad_a"], "identidad", "aceptacion_aviso")
    vistas_b = ids_de(entorno, actores["entidad_b"], "identidad", "aceptacion_aviso")
    assert vistas_a == de_la_entidad(semilla, "aceptacion_aviso", ids.org_a)
    assert vistas_b == de_la_entidad(semilla, "aceptacion_aviso", ids.org_b)
    assert vistas_a and vistas_b and not vistas_a & vistas_b, "el cero de la otra entidad no es falta de datos"
    for nombre in ("admin_a", "consulta_a"):
        assert ids_de(entorno, actores[nombre], "identidad", "aceptacion_aviso") == vistas_a
    propias = {f["id"] for f in semilla["aceptacion_aviso"] if f["beneficiario_id"] == ids.juan}
    assert propias and ids_de(entorno, actores["comerciante_a"], "identidad", "aceptacion_aviso") == propias
    assert ids_de(entorno, actores["entregador_a"], "identidad", "aceptacion_aviso") == set()
    assert ids_de(entorno, Claims(), "identidad", "aceptacion_aviso") == set()


def _aceptacion(org: str, beneficiario: str, ahora: datetime) -> dict[str, Any]:
    return {"organizacion_id": org, "beneficiario_id": beneficiario, "aviso_version": AVISO, "aceptado_en": ahora}


def test_matriz_aceptacion_solo_la_registra_quien_opera_el_padron_del_beneficiario(entorno, actores, ids):
    ahora = datetime.now(timezone.utc)
    for nombre in ("entidad_b", "admin_b", "consulta_a", "entregador_a", "comerciante_a"):
        with pytest.raises((Prohibido, ValorInvalido, NoEncontrado)):
            with entorno.sesion(actores[nombre]) as s:
                s.repo("identidad").insertar("aceptacion_aviso", _aceptacion(ids.org_a, ids.juan, ahora))
    # Control: quien opera el padrón de A sí la registra, para un beneficiario nuevo de A.
    with entorno.sesion(actores["entidad_a"]) as s:
        nuevo = s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a))
        assert s.repo("identidad").insertar("aceptacion_aviso", _aceptacion(ids.org_a, nuevo["id"], ahora))["id"]


def test_matriz_aceptacion_no_se_edita_y_solo_la_anula_su_entidad(entorno, actores, ids, semilla):
    aceptacion = next(f["id"] for f in semilla["aceptacion_aviso"] if f["organizacion_id"] == ids.org_a)
    for nombre in ("entidad_a", "admin_a"):  # ni siquiera su entidad cambia lo aceptado
        for cambio in ({"aviso_version": "v9"}, {"aceptado_en": datetime.now(timezone.utc)}, {"beneficiario_id": ids.pedro}):
            with pytest.raises((Prohibido, ValorInvalido, NoEncontrado)):
                with entorno.sesion(actores[nombre]) as s:
                    s.repo("identidad").actualizar("aceptacion_aviso", aceptacion, cambio)
    for nombre in ("entidad_b", "admin_b", "consulta_a", "entregador_a", "comerciante_a"):
        with pytest.raises((Prohibido, NoEncontrado)):
            with entorno.sesion(actores[nombre]) as s:
                s.repo("identidad").anular("aceptacion_aviso", aceptacion, "prueba")
    with entorno.sesion(actores["entidad_a"]) as s:  # control: la anula su entidad, con motivo
        assert s.repo("identidad").anular("aceptacion_aviso", aceptacion, "registro duplicado")["anulado_en"] is not None


def conceder_a_b(entorno, actores, ids) -> str:
    with entorno.sesion(actores["admin_a"]) as s:
        return contrato.conceder_lectura(s, organizacion_receptora_id=ids.org_b)["id"]


def test_matriz_concesion_la_ven_solo_los_admin_de_las_dos_entidades(entorno, actores, ids):
    concesion = conceder_a_b(entorno, actores, ids)
    for nombre in ("admin_a", "admin_b"):
        assert ids_de(entorno, actores[nombre], "identidad", "concesion") == {concesion}, nombre
    sin_acceso = ("entidad_a", "entidad_b", "consulta_a", "entregador_a", "entregador_b", "comerciante_a")
    for nombre in sin_acceso:
        assert ids_de(entorno, actores[nombre], "identidad", "concesion") == set(), nombre
    assert ids_de(entorno, Claims(), "identidad", "concesion") == set()


def _fila_de_concesion(claims: Claims, org: str, receptora: str, ahora: datetime) -> dict[str, Any]:
    return {
        "organizacion_id": org, "organizacion_receptora_id": receptora, "alcance": "datos_personales_padron",
        "creado_por": str(claims.usuario_id), "vence_en": ahora + timedelta(days=30),
    }


def test_matriz_concesion_solo_la_da_el_admin_de_la_duena_a_su_nombre(entorno, actores, ids):
    ahora = datetime.now(timezone.utc)
    intentos = (  # (quién, a nombre de qué entidad, quién figura como autor)
        ("entidad_a", ids.org_a, "entidad_a"),   # el operador de la dueña no concede
        ("consulta_a", ids.org_a, "consulta_a"),
        ("entregador_a", ids.org_a, "entregador_a"),
        ("comerciante_a", ids.org_a, "comerciante_a"),
        ("admin_b", ids.org_a, "admin_b"),       # el admin de otra entidad no concede a nombre de A
        ("admin_a", ids.org_a, "entidad_a"),     # ni pone a otra persona como autora
    )
    for quien, org, autor in intentos:
        with pytest.raises((Prohibido, ValorInvalido)):
            with entorno.sesion(actores[quien]) as s:
                s.repo("identidad").insertar(
                    "concesion", _fila_de_concesion(actores[autor], org, ids.org_b, ahora))
    with entorno.sesion(actores["admin_a"]) as s:
        assert s.repo("identidad").listar("concesion", incluir_anuladas=True) == []
        # Control: el admin de la dueña, a su nombre, sí concede.
        assert s.repo("identidad").insertar(
            "concesion", _fila_de_concesion(actores["admin_a"], ids.org_a, ids.org_b, ahora))["id"]


def test_matriz_concesion_solo_la_anula_el_admin_de_la_duena_y_no_cambia_sus_terminos(entorno, actores, ids):
    concesion = conceder_a_b(entorno, actores, ids)
    for nombre in ("admin_b", "entidad_a", "entidad_b", "consulta_a", "entregador_a", "comerciante_a"):
        with pytest.raises((Prohibido, NoEncontrado)):
            with entorno.sesion(actores[nombre]) as s:
                s.repo("identidad").anular("concesion", concesion, "prueba")
    for cambio in ({"vence_en": datetime.now(timezone.utc) + timedelta(days=300)}, {"organizacion_receptora_id": ids.org_a}):
        with pytest.raises((Prohibido, ValorInvalido)):
            with entorno.sesion(actores["admin_a"]) as s:
                s.repo("identidad").actualizar("concesion", concesion, cambio)
    with entorno.sesion(actores["admin_a"]) as s:  # control: la anula su administrador, con fecha, autor y motivo
        anulada = contrato.anular_concesion(s, concesion, "ya no hace falta")
    assert anulada["anulado_en"] and anulada["anulado_por"] == str(actores["admin_a"].usuario_id)
    with entorno.sesion(actores["entidad_b"]) as s:
        assert contrato.listar_padron_concedido(s, ids.org_a) == []


# ================================================ catálogo de ofertas y avisos (ADR 0016)

def test_matriz_oferta_la_lee_cualquiera_y_nadie_la_escribe(entorno, actores, semilla):
    esperadas = {f["codigo"] for f in semilla["oferta"]}
    assert esperadas
    for nombre, claims in {**actores, "ciudadania": Claims()}.items():
        assert ids_de(entorno, claims, "oferta", "oferta") == esperadas, nombre
    primera = semilla["oferta"][0]
    nueva = {k: v for k, v in primera.items() if k not in _SISTEMA} | {"codigo": "OF-INTRUSA"}
    for nombre in ("admin_a", "entidad_a", "entidad_b", "consulta_a", "entregador_a", "comerciante_a"):
        with pytest.raises((Prohibido, ValorInvalido)):
            with entorno.sesion(actores[nombre]) as s:
                s.repo("oferta").insertar("oferta", nueva)
        with pytest.raises((Prohibido, ValorInvalido, NoEncontrado)):
            with entorno.sesion(actores[nombre]) as s:
                s.repo("oferta").actualizar("oferta", primera["codigo"], {"nombre": "Otro nombre"})
    assert ids_de(entorno, actores["admin_a"], "oferta", "oferta") == esperadas


def test_matriz_aviso_oferta_lo_ven_la_entidad_duena_y_el_comerciante_del_negocio(entorno, actores, ids, semilla):
    propios = {f["id"] for f in semilla["aviso_oferta"] if f["organizacion_id"] == ids.org_a}
    del_comerciante = {f["id"] for f in semilla["aviso_oferta"] if f["beneficiario_id"] == ids.juan}
    assert propios and del_comerciante
    for nombre in ("entidad_a", "admin_a", "consulta_a"):
        assert ids_de(entorno, actores[nombre], "oferta", "aviso_oferta") == propios, nombre
    assert ids_de(entorno, actores["comerciante_a"], "oferta", "aviso_oferta") == del_comerciante
    for nombre in ("entidad_b", "admin_b", "entregador_a", "entregador_b"):
        assert ids_de(entorno, actores[nombre], "oferta", "aviso_oferta") == set(), nombre
    assert ids_de(entorno, Claims(), "oferta", "aviso_oferta") == set()


def test_matriz_aviso_oferta_solo_lo_confirma_quien_opera_la_entidad_a_su_nombre(entorno, actores, ids, semilla):
    def aviso(autor: str, org: str = ids.org_a) -> dict[str, Any]:
        return copia(semilla, "aviso_oferta", ids.org_a, organizacion_id=org, oferta_codigo="OF-M10",
                     confirmado_por=str(actores[autor].usuario_id))

    for quien, autor in (("entidad_b", "entidad_b"), ("consulta_a", "consulta_a"), ("entregador_a", "entregador_a"),
                         ("comerciante_a", "comerciante_a"), ("entidad_a", "entidad_b")):  # ni a nombre de otra persona
        with pytest.raises((Prohibido, ValorInvalido)):
            with entorno.sesion(actores[quien]) as s:
                s.repo("oferta").insertar("aviso_oferta", aviso(autor))
    with entorno.sesion(actores["entidad_a"]) as s:  # control: quien opera la entidad, a su nombre, sí lo confirma
        assert s.repo("oferta").insertar("aviso_oferta", aviso("entidad_a"))["id"]


def test_matriz_aviso_oferta_solo_lo_anula_quien_opera_la_entidad_y_no_cambia(entorno, actores, ids, semilla):
    aviso_id = next(f["id"] for f in semilla["aviso_oferta"] if f["organizacion_id"] == ids.org_a)
    for nombre in ("entidad_b", "admin_b", "consulta_a", "entregador_a", "comerciante_a"):
        with pytest.raises((Prohibido, NoEncontrado)):
            with entorno.sesion(actores[nombre]) as s:
                s.repo("oferta").anular("aviso_oferta", aviso_id, "prueba")
    with pytest.raises((Prohibido, ValorInvalido)):  # ni quien opera cambia lo confirmado
        with entorno.sesion(actores["entidad_a"]) as s:
            s.repo("oferta").actualizar("aviso_oferta", aviso_id, {"motivos": "Otro motivo"})
    with entorno.sesion(actores["entidad_a"]) as s:  # control: lo anula su entidad, con motivo
        assert s.repo("oferta").anular("aviso_oferta", aviso_id, "ya no aplica")["anulado_en"] is not None


# ------------------------------------- la guarda de cobertura de la matriz (CA-10)

def test_toda_tabla_del_esquema_tiene_su_fila_en_la_matriz():
    """Una tabla nueva sin su fila y sus tres intentos deja el CI en rojo (CA-10, regla 3 de AGENTS.md)."""
    faltan = sorted(set(esquema.TABLAS) - set(FILAS_DE_LA_MATRIZ))
    assert not faltan, (
        f"Tablas nuevas sin fila en la matriz: {', '.join(faltan)}. Agréguelas a FILAS_DE_LA_MATRIZ en "
        "tests/test_matriz_acceso.py con la fila de docs/producto/actores-y-permisos.md que protegen y "
        "una prueba por intento (leer, insertar, actualizar) que intente lo no permitido."
    )
    sobran = sorted(set(FILAS_DE_LA_MATRIZ) - set(esquema.TABLAS))
    assert not sobran, f"Filas de la matriz de tablas que ya no existen: {', '.join(sobran)}"
    for tabla, (_, intentos) in FILAS_DE_LA_MATRIZ.items():
        assert set(intentos) == set(INTENTOS_EXIGIDOS), f"{tabla}: debe declarar exactamente los intentos {INTENTOS_EXIGIDOS}"
        for exigido, pruebas in intentos.items():
            assert pruebas, f"{tabla}: falta una prueba que intente {exigido} lo no permitido"
            for nombre in pruebas:
                prueba = globals().get(nombre)
                assert callable(prueba), f"{tabla}/{exigido}: la prueba {nombre} no existe en este archivo"
                marcas = {m.name for m in getattr(prueba, "pytestmark", [])}
                assert "xfail" not in marcas, f"{tabla}/{exigido}: {nombre} es un defecto conocido, no protege nada todavía"


@pytest.mark.postgres
def test_toda_tabla_de_postgres_esta_en_el_esquema_o_es_interna(base_pg):
    """Una tabla creada solo en SQL (sin registrar en el esquema) no se escapa de la matriz."""
    internas = {"auditoria", "migracion_aplicada", "cuenta_acceso", "sesion_acceso", "enlace_acceso"}
    with base_pg.admin() as conn:
        reales = {
            r[0] for r in conn.execute(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                " WHERE n.nspname = 'traza' AND c.relkind = 'r'").fetchall()
        }
    sin_registrar = sorted(reales - set(esquema.TABLAS) - internas)
    assert not sin_registrar, (
        f"Tablas de PostgreSQL fuera del esquema y de la matriz: {', '.join(sin_registrar)}. Regístrelas en "
        "nucleo/datos/esquema.py y agregue su fila a FILAS_DE_LA_MATRIZ."
    )
    assert set(FILAS_DE_LA_MATRIZ) <= reales


# ================================================ CA-11, CA-12 y CA-13, la bitácora

@pytest.mark.parametrize("quien", ["entidad_a", "consulta_a", "entregador_a", "comerciante_a", "admin_b", "entidad_b"])
def test_matriz_la_bitacora_de_una_entidad_solo_la_lee_su_admin(entorno, api, actores, ids, quien):
    """Complementa test_contrato_datos.py::test_cada_organizacion_ve_solo_su_auditoria_y_solo_un_administrador:
    el cero de cada rol es con entradas existentes, por el repositorio, por la API y, en PostgreSQL, por SQL directo."""
    accion_de_auditoria_en_a(entorno, actores, ids)
    with entorno.sesion(actores["admin_a"]) as s:  # control: el admin de A sí la ve, con entradas
        propias = s.repo("auditoria").listar_auditoria()
    assert propias and {f["organizacion_id"] for f in propias} == {ids.org_a}

    with entorno.sesion(actores[quien]) as s:
        vistas = s.repo("auditoria").listar_auditoria()
    por_api = api.get("/api/auditoria/eventos", headers=cabeceras(actores[quien])).json()["datos"]
    assert [f for f in vistas + por_api if f["organizacion_id"] == ids.org_a] == []
    if quien != "admin_b":  # el admin de B puede ver su propia bitácora, que aquí está vacía
        assert vistas == [] and por_api == []
    if entorno.backend == "postgres":
        with db.transaccion(actores[quien], pool=entorno.base.pool) as conn:
            assert conn.execute(
                "SELECT count(*) AS n FROM traza.auditoria WHERE organizacion_id = %s", (ids.org_a,)).fetchone()["n"] == 0


def test_ca11_el_repositorio_no_ofrece_via_para_cambiar_la_auditoria(entorno, actores):
    """La bitácora solo se escribe con `auditar()`: no hay tabla registrada que `actualizar`, `anular` o `insertar` acepten.

    Es una garantía de la capa de repositorio, que es código común a los dos backends: el rechazo sale del
    registro del esquema (la auditoría no está en TABLAS), no de la base. Lo que la base garantiza por sí
    sola (UPDATE, DELETE y TRUNCATE rechazados con el rol de la API y con el administrador) lo prueba
    test_postgres.py, citado en el encabezado; esta prueba sostiene lo mismo para el backend JSON.
    """
    admin = actores["admin_a"]
    with entorno.sesion(admin) as s:
        s.repo("identidad").auditar("prueba.ca11", "beneficiario")
        s.repo("identidad").auditar("prueba.ca11", "beneficiario")
        antes = s.repo("auditoria").listar_auditoria()
    assert len(antes) == 2

    with entorno.sesion(admin) as s:
        repo = s.repo("auditoria")
        with pytest.raises(ValorInvalido):
            repo.actualizar("auditoria", antes[0]["id"], {"accion": "otra"})
        with pytest.raises(ValorInvalido):
            repo.anular("auditoria", antes[0]["id"], "borrar rastro")
        with pytest.raises(ValorInvalido):
            repo.insertar("auditoria", {"accion": "falsa", "entidad": "x"})
        with pytest.raises(ValorInvalido):
            repo.listar("auditoria")
    with entorno.sesion(admin) as s:
        assert s.repo("auditoria").listar_auditoria() == antes
        assert s.repo("auditoria").verificar_auditoria() is None


def _crear_cuenta(s, ids):
    fila = s.repo("identidad").insertar("usuario_organizacion", {
        "usuario_id": str(uuid.uuid4()), "organizacion_id": ids.org_a, "rol": "consulta",
        "nombre_visible": "Veedor Nuevo (FICTICIO)"})
    return "usuario_organizacion.insertar", "usuario_organizacion", fila["id"]


def _crear_entregador(s, ids):
    usuario = str(uuid.uuid4())
    s.repo("identidad").insertar("usuario_organizacion", {
        "usuario_id": usuario, "organizacion_id": ids.org_a, "rol": "entregador", "nombre_visible": "Entregador Tres (FICTICIO)"})
    fila = s.repo("identidad").insertar("entregador", {"organizacion_id": ids.org_a, "usuario_id": usuario})
    return "entregador.insertar", "entregador", fila["id"]


def _anular_entregador(s, ids):
    s.repo("identidad").anular("entregador", ids.entregador, "baja de prueba")
    return "entregador.anular", "entregador", ids.entregador


def _actualizar_negocio(s, ids):
    s.repo("registro").actualizar("negocio", ids.negocios[ids.marta], {"actividad": "venta de jugos"})
    return "negocio.actualizar", "negocio", ids.negocios[ids.marta]


@pytest.mark.parametrize("actor,rol,accion", [
    pytest.param("admin_a", "admin", _crear_cuenta, id="crear-cuenta"),
    pytest.param("admin_a", "admin", _crear_entregador, id="crear-entregador"),
    pytest.param("admin_a", "admin", _anular_entregador, id="anular-entregador"),
    pytest.param("entidad_a", "entidad", _actualizar_negocio, id="operador-actualiza-negocio"),
])
def test_ca13_una_accion_auditada_deja_quien_organizacion_que_objeto_y_cuando(entorno, actores, ids, actor, rol, accion):
    antes = datetime.now(timezone.utc) - timedelta(seconds=5)
    with entorno.sesion(actores[actor]) as s:
        nombre, entidad, objeto = accion(s, ids)
    despues = datetime.now(timezone.utc) + timedelta(seconds=5)

    with entorno.sesion(actores["admin_a"]) as s:
        filas = s.repo("auditoria").listar_auditoria()
        assert s.repo("auditoria").verificar_auditoria() is None
    fila = filas[-1]
    assert fila["usuario_id"] == str(actores[actor].usuario_id), "quién"
    assert fila["organizacion_id"] == ids.org_a and fila["rol"] == rol, "a qué organización"
    assert fila["accion"] == nombre, "qué hizo"
    assert (fila["entidad"], fila["entidad_id"]) == (entidad, objeto), "sobre qué objeto"
    ocurrido = datetime.fromisoformat(fila["ocurrido_en"])
    assert ocurrido.utcoffset() is not None, "cuándo, con zona horaria"
    assert antes <= ocurrido <= despues
    if entorno.backend == "postgres":
        # El lector convierte siempre a UTC: la zona se comprueba en el valor guardado, sin pasar por él.
        with entorno.base.admin() as conn:
            guardado, tipo = conn.execute(
                "SELECT ocurrido_en, pg_typeof(ocurrido_en)::text FROM traza.auditoria WHERE id = %s", (fila["id"],)
            ).fetchone()
        assert tipo == "timestamp with time zone"
        assert guardado.tzinfo is not None and antes <= guardado <= despues


def _eventos_de_acceso(entorno, accion: str) -> list[dict]:
    return [f for f in auditoria_cruda(entorno) if f["accion"] == accion]


def test_ca13_el_inicio_de_sesion_deja_quien_y_cuando_en_el_detalle(entorno, api, ids, cuentas_listas):
    """Los eventos de acceso se escriben sin claims (aún no hay sesión): el quién queda en el detalle."""
    antes = datetime.now(timezone.utc) - timedelta(seconds=5)
    assert api.post("/api/identidad/sesion", json=ingreso(ANALISTA_A)).status_code == 200
    despues = datetime.now(timezone.utc) + timedelta(seconds=5)

    (fila,) = _eventos_de_acceso(entorno, "acceso.inicio")
    assert fila["detalle"]["usuario_id"] == ANALISTA_A, "quién"
    assert (fila["detalle"]["organizacion_id"], fila["detalle"]["rol"]) == (ids.org_a, "entidad"), "a qué organización"
    assert fila["entidad"] == "sesion_acceso" and fila["entidad_id"], "sobre qué objeto"
    ocurrido = fila["ocurrido_en"] if isinstance(fila["ocurrido_en"], datetime) else datetime.fromisoformat(fila["ocurrido_en"])
    assert ocurrido.utcoffset() is not None and antes <= ocurrido <= despues, "cuándo, con zona horaria"
    assert "telefono" not in json.dumps(fila["detalle"]) and ingreso(ANALISTA_A)["identificador"] not in json.dumps(fila["detalle"])


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "defecto (a confirmar con producto): los eventos de acceso (acceso.inicio, acceso.fallido, acceso.cierre y los "
    "del enlace) se escriben con SIN_CLAIMS, así que usuario_id, organizacion_id y rol quedan NULL en la bitácora "
    "y la política de lectura, que filtra por organizacion_id, hace que el administrador de la entidad no vea los "
    "accesos de su gente. El quién solo está en el detalle. Si producto quiere que los vea, nucleo/sesion.py debe "
    "fijar usuario_id y organizacion_id de la fila a partir de la sesión abierta (CA-13)."))
def test_ca13_el_admin_de_la_entidad_ve_los_accesos_de_su_gente(entorno, api, actores, ids, cuentas_listas):
    assert api.post("/api/identidad/sesion", json=ingreso(ANALISTA_A)).status_code == 200
    with entorno.sesion(actores["admin_a"]) as s:
        vistos = [f for f in s.repo("auditoria").listar_auditoria() if f["accion"] == "acceso.inicio"]
    assert len(vistos) == 1
    assert (vistos[0]["usuario_id"], vistos[0]["organizacion_id"]) == (ANALISTA_A, ids.org_a)


# ============================================ CL-3, sin bitácora no hay acción

@pytest.fixture
def romper_auditoria(entorno, monkeypatch) -> Callable[[], None]:
    """Devuelve la función que deja la bitácora sin poder escribirse. Se llama cuando la prueba ya preparó sus datos."""

    def romper() -> None:
        if entorno.backend == "json":
            def falla(self, *args, **kwargs):
                raise OSError(MENSAJE_CAIDA)

            monkeypatch.setattr(SesionJson, "insertar_auditoria", falla)
            return
        with entorno.base.admin() as conn:
            conn.execute(
                "CREATE FUNCTION traza.simular_auditoria_caida() RETURNS trigger LANGUAGE plpgsql AS $$"
                " BEGIN RAISE EXCEPTION 'auditoría no disponible (simulado)' USING ERRCODE = 'XX000'; END $$")
            conn.execute(
                "CREATE TRIGGER trg_zz_auditoria_caida BEFORE INSERT ON traza.auditoria"
                " FOR EACH ROW EXECUTE FUNCTION traza.simular_auditoria_caida()")

    return romper


CAIDA = re.escape(MENSAJE_CAIDA)


@pytest.mark.parametrize("operacion", ["insertar", "actualizar", "anular", "auditar_directo"])
def test_cl3_si_la_auditoria_no_se_puede_escribir_la_accion_no_se_completa(entorno, actores, ids, romper_auditoria, operacion):
    nuevo, negocio = str(uuid.uuid4()), ids.negocios[ids.marta]
    acciones = {
        "insertar": lambda s: s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a, id=nuevo)),
        "actualizar": lambda s: s.repo("registro").actualizar("negocio", negocio, {"actividad": "cambiada"}),
        "anular": lambda s: s.repo("registro").anular("negocio", negocio, "prueba de CL-3"),
        # Registrar un hecho de lectura con la bitácora caída: auditar() debe fallar, no tragarse el error.
        "auditar_directo": lambda s: s.repo("identidad").auditar("consulta.beneficiario", "beneficiario", ids.juan),
    }
    romper_auditoria()
    with pytest.raises(Exception, match=CAIDA):
        with entorno.sesion(actores["entidad_a"]) as s:
            acciones[operacion](s)

    with entorno.sesion(actores["entidad_a"]) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo) is None, "no quedó el registro nuevo"
        fila = s.repo("registro").obtener("negocio", negocio)
        assert fila["actividad"] == "venta de frutas" and fila["anulado_en"] is None, "no quedó el cambio"
    with entorno.sesion(actores["admin_a"]) as s:
        assert s.repo("auditoria").listar_auditoria() == []


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "defecto: la consulta de datos personales no se audita (CA-14). GET /api/identidad/beneficiarios/{id} lee "
    "por la ruta genérica de nucleo/lectura.py, que no escribe en la bitácora; por eso con la bitácora caída la "
    "lectura igual devuelve el dato (CL-3) y con la bitácora sana no deja entrada."))
def test_cl3_la_consulta_de_un_beneficiario_no_se_completa_si_no_se_puede_auditar(entorno, api, actores, ids, romper_auditoria):
    romper_auditoria()
    resultado = intento(lambda: api.get(f"/api/identidad/beneficiarios/{ids.juan}", headers=cabeceras(actores["entidad_a"])))
    assert re.search(CAIDA, resultado), f"la lectura debía fallar con la bitácora caída y fue: {resultado}"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    "defecto: la consulta de datos personales no se audita (CA-14). La ruta de lectura de beneficiarios no deja "
    "entrada de bitácora con quién consultó, a qué beneficiario y cuándo; la bitácora queda en cero."))
def test_ca14_consultar_un_beneficiario_deja_quien_a_cual_y_cuando_sin_copiar_el_dato(entorno, api, actores, ids):
    antes = datetime.now(timezone.utc) - timedelta(seconds=5)
    respuesta = api.get(f"/api/identidad/beneficiarios/{ids.juan}", headers=cabeceras(actores["entidad_a"]))
    despues = datetime.now(timezone.utc) + timedelta(seconds=5)
    assert respuesta.status_code == 200, "control: la consulta se hizo"
    with entorno.sesion(actores["admin_a"]) as s:
        consultas = [f for f in s.repo("auditoria").listar_auditoria() if f["entidad"] == "beneficiario"]
    assert len(consultas) == 1, "debe quedar una entrada de la consulta"
    fila = consultas[0]
    assert fila["usuario_id"] == str(actores["entidad_a"].usuario_id) and fila["organizacion_id"] == ids.org_a
    assert fila["entidad_id"] == ids.juan, "a qué beneficiario, por su identificador interno"
    assert antes <= datetime.fromisoformat(fila["ocurrido_en"]) <= despues
    assert not {"documento", "telefono", "contacto", "seudonimo"} & {k.lower() for k in fila["detalle"]}
    assert str(respuesta.json().get("contacto_cifrado")) not in json.dumps(fila["detalle"])


def test_cl3_el_enlace_de_acceso_no_se_emite_si_no_se_puede_auditar(entorno, actores, romper_auditoria):
    usuario = nuevo_comerciante(actores, telefono="3990000088")
    romper_auditoria()
    with pytest.raises(Exception, match=CAIDA):
        with entorno.sesion(actores["entidad_a"]) as s:
            contrato.emitir_enlace_de_acceso(s, usuario_id=UUID(usuario))
    if entorno.backend == "json":
        assert entorno.almacen._enlaces == {}
    else:
        with entorno.base.admin() as conn:
            assert conn.execute("SELECT count(*) FROM traza.enlace_acceso").fetchone()[0] == 0


def test_cl3_el_inicio_de_sesion_no_abre_sesion_si_no_se_puede_auditar(entorno, api, cuentas_listas, romper_auditoria):
    romper_auditoria()
    with pytest.raises(Exception, match=CAIDA):
        api.post("/api/identidad/sesion", json=ingreso(ANALISTA_A))
    assert api.get("/api/identidad/sesion").status_code == 401
    if entorno.backend == "json":
        assert entorno.almacen._sesiones == {}
    else:
        with entorno.base.admin() as conn:
            assert conn.execute("SELECT count(*) FROM traza.sesion_acceso").fetchone()[0] == 0
