"""Datos personales del beneficiario (issue #12): CA-14 a CA-17, CA-19, CL-3, CL-5, CL-6 y CL-7.

Corre contra los dos backends: JSON y PostgreSQL (estas últimas se saltan si no hay base).
Todo es ficticio. Lo que ya cubre otra prueba se cita aquí y no se repite:

- CA-15, la normalización y el determinismo del seudónimo: `test_seudonimo.py`.
- CA-17, que un texto cifrado no se pueda mover a otra fila ni a otro campo: `test_seudonimo.py`
  (la función) y `test_postgres.py` (la base). Aquí se prueba además por la capa de aplicación.
- CL-7, que falte una llave y la API no arranque nombrando solo claves: `test_http.py` y
  `test_configuracion.py`; aquí se agregan las tres llaves de datos personales.
- CA-18, el QR: la tabla `identificador_qr` entró con el #57 y su prueba, `test_identificador_qr.py`, comprueba que
  entidad, consulta, entregador y ciudadanía ven cero filas y solo el comerciante el suyo; `test_contrato_datos.py` lo
  repite en los conteos por actor.
"""

from __future__ import annotations

import ast
import base64
import copy
import hashlib
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from psycopg import errors
from psycopg.rows import dict_row

from app.config import get_config
from app.main import crear_app
from app.modulos.identidad import contrato
from app.modulos.identidad.contrato import AvisoNoAceptado, TelefonoAmbiguo
from app.modulos.registro import catalogos
from app.nucleo import configuracion, datos, db, eventos, seudonimo
from app.nucleo.claims import Claims
from app.nucleo.configuracion import ConfigInvalida
from app.nucleo.datos import esquema
from app.nucleo.datos.base import RepositorioBase
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.datos.protocolo import Conflicto, ErrorDeDatos, NoEncontrado, Prohibido, ValorInvalido
from app.nucleo.datos.semilla import DIR_SEMILLA, leer_semilla
from app.nucleo.seudonimo import CifradoInvalido

from .conftest import SRC

DOCUMENTO = ("CC", "1.234.567")
TELEFONO = "+57 300 123 4567"
NOMBRE = "Rosa Prueba (FICTICIO)"
VERSION_AVISO = "v1-mvp-ficticio"


class Reloj:
    """Reloj de las pruebas: el real, salvo que una prueba lo fije."""

    def __init__(self) -> None:
        self.fijo: datetime | None = None

    def __call__(self) -> datetime:
        return self.fijo or datetime.now(timezone.utc)


@pytest.fixture
def reloj() -> Reloj:
    return Reloj()


def _almacen_postgres(base, reloj) -> AlmacenPostgres:
    nuevo = AlmacenPostgres(pool=base.pool, reloj=reloj)
    nuevo._base = base  # para mirar las columnas tal como están en la base
    datos.reiniciar(nuevo)
    return nuevo


@pytest.fixture(params=["json", "postgres"])
def almacen(request, reloj):
    if request.param == "postgres":
        return _almacen_postgres(request.getfixturevalue("base_pg"), reloj)
    nuevo = AlmacenJson(reloj=reloj)
    datos.reiniciar(nuevo)
    return nuevo


@pytest.fixture
def almacen_pg(base_pg, reloj) -> AlmacenPostgres:
    """Solo PostgreSQL: para las barreras que son propias de la base."""
    return _almacen_postgres(base_pg, reloj)


@pytest.fixture
def consulta_a(personas) -> Claims:
    return Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "consulta")


def crear(almacen, claims, *, documento=DOCUMENTO, telefono=TELEFONO, nombre=NOMBRE, extra=None, **kw):
    """Crea un beneficiario por el contrato, aceptando el aviso vigente, y devuelve su fila."""
    contacto = {"nombre": nombre, "telefono": telefono, **(extra or {})}
    with almacen.sesion(claims) as s:
        kw.setdefault("aviso_version", contrato.aviso_vigente(s)["version"])
        return contrato.crear_beneficiario(
            s, tipo_documento=documento[0], numero_documento=documento[1], contacto=contacto, **kw)


def conteos(almacen, claims) -> dict[str, int]:
    with almacen.sesion(claims) as s:
        repo = s.repo("identidad")
        return {
            "beneficiario": len(repo.listar("beneficiario", incluir_anuladas=True)),
            "aceptacion_aviso": len(repo.listar("aceptacion_aviso", incluir_anuladas=True)),
            "auditoria": len(s.repo("auditoria").listar_auditoria()),
        }


def auditoria(almacen, admin: Claims) -> list[dict]:
    with almacen.sesion(admin) as s:
        return s.repo("auditoria").listar_auditoria()


def fila_cruda(almacen, beneficiario_id: str) -> dict:
    """La fila tal como está guardada, sin pasar por las políticas ni la proyección.

    Los binarios salen como bytes en los dos backends.
    """
    if almacen.backend == "json":
        guardada = dict(almacen._tablas["beneficiario"][beneficiario_id])
        for col in esquema.tabla("beneficiario").columnas:
            if col.tipo == "bytea" and guardada[col.nombre] is not None:
                guardada[col.nombre] = base64.b64decode(guardada[col.nombre])
        return guardada
    with almacen._base.admin() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            fila = cur.execute("SELECT * FROM traza.beneficiario WHERE id = %s", (beneficiario_id,)).fetchone()
    assert fila is not None
    return {k: (bytes(v) if isinstance(v, (bytes, memoryview)) else v) for k, v in fila.items()}


def hmac_independiente(llave: bytes, *partes: bytes) -> bytes:
    return hmac.new(llave, b"\x1f".join(partes), hashlib.sha256).digest()


# ============================================================ CA-19 el aviso

def test_la_version_vigente_del_aviso_trae_su_hash_y_su_fecha(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s:
        aviso = contrato.aviso_vigente(s)
    assert aviso["version"] == VERSION_AVISO
    assert base64.b64decode(aviso["hash_contenido"]) == hashlib.sha256(aviso["texto"].encode("utf-8")).digest()
    assert datetime.fromisoformat(aviso["vigente_desde"]).tzinfo is not None


def test_el_texto_del_aviso_es_el_que_muestra_el_registro():
    """Si el registro cambia su texto, hay que publicar una versión nueva en identidad."""
    fila = next(f for f in leer_semilla()["aviso_tratamiento"] if f["version"] == catalogos.AVISO_TRATAMIENTO_VERSION)
    assert fila["texto"] == catalogos.AVISO_TRATAMIENTO_TEXTO


def test_cualquier_sesion_autenticada_lee_los_avisos_y_la_ciudadania_no(almacen, personas):
    for persona in ("entidad_a", "entregador_a", "comerciante_a"):
        with almacen.sesion(personas[persona]) as s:
            assert [f["version"] for f in s.repo("identidad").listar("aviso_tratamiento")] == [VERSION_AVISO]
    with almacen.sesion(Claims()) as s:
        assert s.repo("identidad").listar("aviso_tratamiento") == []


def test_la_aplicacion_no_publica_ni_cambia_versiones_del_aviso(almacen, personas):
    texto = "Texto nuevo"
    nueva = {
        "version": "v2", "texto": texto, "hash_contenido": hashlib.sha256(texto.encode()).digest(),
        "vigente_desde": datetime.now(timezone.utc),
    }
    with pytest.raises(Prohibido):
        with almacen.sesion(personas["admin_a"]) as s:
            s.repo("identidad").insertar("aviso_tratamiento", nueva)
    for cambio in ({"texto": "otro texto"}, {"vigente_desde": datetime.now(timezone.utc)}):
        with pytest.raises(ValorInvalido):
            with almacen.sesion(personas["admin_a"]) as s:
                s.repo("identidad").actualizar("aviso_tratamiento", VERSION_AVISO, cambio)
    with pytest.raises(Prohibido):  # tampoco se anula desde la API
        with almacen.sesion(personas["admin_a"]) as s:
            s.repo("identidad").anular("aviso_tratamiento", VERSION_AVISO, "prueba")


def test_el_aviso_aun_no_vigente_no_se_acepta(almacen, personas, reloj):
    reloj.fijo = datetime(2026, 12, 1, tzinfo=timezone.utc)  # la versión vale desde el 2026-12-12
    with almacen.sesion(personas["entidad_a"]) as s:
        with pytest.raises(AvisoNoAceptado):
            contrato.aviso_vigente(s)
    antes = conteos(almacen, personas["admin_a"])
    with pytest.raises(AvisoNoAceptado):
        crear(almacen, personas["entidad_a"], aviso_version=VERSION_AVISO)
    assert conteos(almacen, personas["admin_a"]) == antes


# ----------------------------------------------------- aceptación del beneficiario

def test_al_guardar_queda_la_aceptacion_con_la_fecha_y_la_version(almacen, personas):
    antes = datetime.now(timezone.utc)
    fila = crear(almacen, personas["entidad_a"])
    despues = datetime.now(timezone.utc)
    with almacen.sesion(personas["admin_a"]) as s:
        aceptaciones = s.repo("identidad").listar("aceptacion_aviso", filtros={"beneficiario_id": fila["id"]})
    assert len(aceptaciones) == 1
    aceptacion = aceptaciones[0]
    assert aceptacion["aviso_version"] == VERSION_AVISO
    assert aceptacion["organizacion_id"] == str(personas["entidad_a"].organizacion_id)
    assert antes <= datetime.fromisoformat(aceptacion["aceptado_en"]) <= despues
    entradas = [a for a in auditoria(almacen, personas["admin_a"]) if a["accion"] == "aviso.aceptado"]
    assert [e["entidad_id"] for e in entradas] == [fila["id"]]
    assert entradas[0]["detalle"]["aviso_version"] == VERSION_AVISO


@pytest.mark.parametrize("version", ["", "   ", "v99-inexistente", 7])
def test_sin_aceptacion_no_se_guarda_nada(almacen, personas, version):
    antes = conteos(almacen, personas["admin_a"])
    with pytest.raises(AvisoNoAceptado):
        with almacen.sesion(personas["entidad_a"]) as s:
            contrato.crear_beneficiario(
                s, tipo_documento="CC", numero_documento="7654321",
                contacto={"telefono": "3001112222"}, aviso_version=version)
    assert conteos(almacen, personas["admin_a"]) == antes


def _origen_de_la_aceptacion(almacen, admin, beneficiario_id: str) -> str:
    entradas = [a for a in auditoria(almacen, admin) if a["accion"] == "aviso.aceptado" and a["entidad_id"] == beneficiario_id]
    assert len(entradas) == 1
    return entradas[0]["detalle"]["origen"]


def test_el_registro_actual_que_manda_la_version_dentro_del_contacto_sigue_funcionando(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s:
        fila = contrato.crear_beneficiario(
            s, tipo_documento="CC", numero_documento="7654321",
            contacto={"telefono": "3001112222", "aviso_version": VERSION_AVISO})
    assert _origen_de_la_aceptacion(almacen, personas["admin_a"], fila["id"]) == "en_el_contacto"


def test_la_version_que_trae_el_contacto_tambien_debe_estar_publicada(almacen, personas):
    antes = conteos(almacen, personas["admin_a"])
    with pytest.raises(AvisoNoAceptado):
        with almacen.sesion(personas["entidad_a"]) as s:
            contrato.crear_beneficiario(
                s, tipo_documento="CC", numero_documento="7654321",
                contacto={"telefono": "3001112222", "aviso_version": "v99-inexistente"})
    assert conteos(almacen, personas["admin_a"]) == antes


def test_sin_indicar_la_version_se_acepta_la_vigente_y_la_auditoria_dice_de_donde_salio(almacen, personas):
    """Los contratos simulados de main llaman sin versión (guion, simulaciones): la aceptación queda
    contra la vigente y la auditoría marca que quien llamó la afirmó, no que la indicó."""
    with almacen.sesion(personas["entidad_a"]) as s:
        sin_version = contrato.crear_beneficiario(
            s, tipo_documento="CC", numero_documento="7654321", contacto={"telefono": "3001112222"})
        con_version = contrato.crear_beneficiario(
            s, tipo_documento="CC", numero_documento="8765432", contacto={"telefono": "3001113333"},
            aviso_version=VERSION_AVISO)
        aceptaciones = s.repo("identidad").listar("aceptacion_aviso")
    assert {a["aviso_version"] for a in aceptaciones if a["beneficiario_id"] in (sin_version["id"], con_version["id"])} == {VERSION_AVISO}
    assert _origen_de_la_aceptacion(almacen, personas["admin_a"], sin_version["id"]) == "vigente_por_defecto"
    assert _origen_de_la_aceptacion(almacen, personas["admin_a"], con_version["id"]) == "indicada"


def test_sin_ninguna_version_publicada_tampoco_se_guarda_aunque_no_se_indique_la_version(almacen, personas, reloj):
    reloj.fijo = datetime(2026, 12, 1, tzinfo=timezone.utc)  # la versión vale desde el 2026-12-12
    antes = conteos(almacen, personas["admin_a"])
    with pytest.raises(AvisoNoAceptado):
        with almacen.sesion(personas["entidad_a"]) as s:
            contrato.crear_beneficiario(
                s, tipo_documento="CC", numero_documento="7654321", contacto={"telefono": "3001112222"})
    assert conteos(almacen, personas["admin_a"]) == antes


@pytest.mark.parametrize("quien", ["consulta", "entregador_a"])
def test_solo_quien_opera_la_organizacion_registra_beneficiarios(almacen, personas, consulta_a, quien):
    claims = consulta_a if quien == "consulta" else personas[quien]
    antes = conteos(almacen, personas["admin_a"])
    with pytest.raises(Prohibido):
        crear(almacen, claims, documento=("CC", "7654321"))
    assert conteos(almacen, personas["admin_a"]) == antes


def test_las_funciones_devuelven_la_fila_del_repositorio_y_proyectar_quita_lo_sensible(almacen, personas):
    """Convención de `identidad.contrato` (la de main): las filas traen el seudónimo y el contacto
    cifrado, y quien las expone a la API las pasa por `esquema.proyectar`."""
    sensibles = set(esquema.tabla("beneficiario").sensibles)
    fila = crear(almacen, personas["entidad_a"])
    assert {"seudonimo_documento", "version_llave", "contacto_cifrado"} <= set(fila)
    assert not sensibles & set(esquema.proyectar("beneficiario", fila))
    with almacen.sesion(personas["entidad_a"]) as s:
        for encontrada in (
            contrato.buscar_beneficiario_por_documento(s, *DOCUMENTO),
            contrato.buscar_beneficiario_por_telefono(s, TELEFONO),
        ):
            assert encontrada is not None and encontrada["id"] == fila["id"]
            assert "seudonimo_documento" in encontrada and "contacto_cifrado" in encontrada


def test_si_falla_la_aceptacion_no_queda_el_beneficiario(almacen, personas, monkeypatch):
    antes = conteos(almacen, personas["admin_a"])
    original = RepositorioBase.insertar

    def insertar(self, tabla, valores):
        if tabla == "aceptacion_aviso":
            raise ErrorDeDatos("falla simulada")
        return original(self, tabla, valores)

    monkeypatch.setattr(RepositorioBase, "insertar", insertar)
    with pytest.raises(ErrorDeDatos):
        crear(almacen, personas["entidad_a"])
    monkeypatch.undo()
    assert conteos(almacen, personas["admin_a"]) == antes


def test_publica_beneficiario_registrado_y_si_un_manejador_falla_se_revierte(almacen, personas):
    recibidos = []
    eventos.suscribir(eventos.BeneficiarioRegistrado, lambda e, s: recibidos.append(e))
    fila = crear(almacen, personas["entidad_a"])
    assert [(str(e.beneficiario_id), str(e.organizacion_id)) for e in recibidos] == [
        (fila["id"], str(personas["entidad_a"].organizacion_id))]

    def falla(evento, sesion):
        raise RuntimeError("el manejador falló")

    eventos.suscribir(eventos.BeneficiarioRegistrado, falla)
    antes = conteos(almacen, personas["admin_a"])
    with pytest.raises(RuntimeError):
        crear(almacen, personas["entidad_a"], documento=("CC", "7654321"))
    assert conteos(almacen, personas["admin_a"]) == antes


def test_quien_solo_lee_o_es_de_otra_organizacion_no_registra_aceptaciones(almacen, personas, consulta_a):
    fila = crear(almacen, personas["entidad_a"])
    aceptacion = {"beneficiario_id": fila["id"], "aviso_version": VERSION_AVISO, "aceptado_en": datetime.now(timezone.utc)}
    with pytest.raises(Prohibido):  # consulta no escribe
        with almacen.sesion(consulta_a) as s:
            s.repo("identidad").insertar("aceptacion_aviso", aceptacion)
    # La otra entidad escribe en su organización, pero no puede aceptar por un beneficiario ajeno.
    with pytest.raises(Prohibido):
        with almacen.sesion(personas["entidad_b"]) as s:
            s.repo("identidad").insertar("aceptacion_aviso", aceptacion)
    with almacen.sesion(personas["entidad_b"]) as s:
        assert s.repo("identidad").listar("aceptacion_aviso", filtros={"beneficiario_id": fila["id"]}) == []


def test_lo_aceptado_no_cambia_y_solo_se_anula(almacen, personas):
    fila = crear(almacen, personas["entidad_a"])
    with almacen.sesion(personas["entidad_a"]) as s:
        aceptacion = s.repo("identidad").listar("aceptacion_aviso", filtros={"beneficiario_id": fila["id"]})[0]
    for cambio in ({"aviso_version": "otra"}, {"aceptado_en": datetime.now(timezone.utc)}, {"beneficiario_id": str(uuid.uuid4())}):
        with pytest.raises(ValorInvalido):
            with almacen.sesion(personas["entidad_a"]) as s:
                s.repo("identidad").actualizar("aceptacion_aviso", aceptacion["id"], cambio)
    with almacen.sesion(personas["admin_a"]) as s:
        anulada = s.repo("identidad").anular("aceptacion_aviso", aceptacion["id"], "prueba de anulación")
    assert anulada["anulado_motivo"] == "prueba de anulación" and anulada["anulado_por"]


# --------------------------------------------- las barreras de la base (solo PostgreSQL)

def test_la_base_rechaza_cambiar_una_aceptacion_aunque_se_salte_el_repositorio(almacen_pg, personas):
    almacen = almacen_pg
    fila = crear(almacen, personas["entidad_a"])
    with pytest.raises(errors.RestrictViolation):
        with db.transaccion(personas["entidad_a"], pool=almacen._pool) as conn:
            conn.execute("UPDATE traza.aceptacion_aviso SET aviso_version = 'otra' WHERE beneficiario_id = %s", (fila["id"],))
    with pytest.raises(errors.InsufficientPrivilege):  # y no acepta por un beneficiario de otra organización
        with db.transaccion(personas["entidad_b"], pool=almacen._pool) as conn:
            conn.execute(
                "INSERT INTO traza.aceptacion_aviso (organizacion_id, beneficiario_id, aviso_version, aceptado_en)"
                " VALUES (%s, %s, %s, now())", (str(personas["entidad_b"].organizacion_id), fila["id"], VERSION_AVISO))


def test_la_base_no_deja_cambiar_el_texto_de_una_version_publicada_ni_un_hash_falso(almacen_pg):
    with almacen_pg._base.admin() as conn:
        with pytest.raises(errors.RestrictViolation):  # ni siquiera el administrador cambia lo publicado
            conn.execute("UPDATE traza.aviso_tratamiento SET texto = 'otro texto' WHERE version = %s", (VERSION_AVISO,))
        with pytest.raises(errors.CheckViolation):  # el hash tiene que ser el del texto
            conn.execute(
                "INSERT INTO traza.aviso_tratamiento (version, texto, hash_contenido, vigente_desde)"
                " VALUES ('v2', 'Texto', %s, now())", (bytes(32),))
        conn.execute(
            "INSERT INTO traza.aviso_tratamiento (version, texto, hash_contenido, vigente_desde)"
            " VALUES ('v2', 'Texto', public.digest(convert_to('Texto', 'UTF8'), 'sha256'), now())")


# ============================================ CA-16 el documento no está en claro

def test_la_base_guarda_el_seudonimo_y_la_version_pero_no_el_documento(almacen, personas):
    fila = crear(almacen, personas["entidad_a"], nombre="Persona Distinta (FICTICIO)")
    cruda = fila_cruda(almacen, fila["id"])
    activa, llaves = configuracion.llaves("seudonimo")
    assert cruda["seudonimo_documento"] == hmac_independiente(llaves[activa], b"traza/documento", b"CC", b"1234567")
    assert cruda["version_llave"] == activa
    contenido = b"".join(v if isinstance(v, bytes) else str(v).encode() for v in cruda.values())
    for claro in (b"1234567", b"1.234.567", b"3001234567", b"Persona Distinta"):
        assert claro not in contenido


def test_dos_registros_del_mismo_documento_dan_el_mismo_seudonimo_aunque_se_escriba_distinto(almacen, personas):
    a = crear(almacen, personas["entidad_a"], documento=("CC", "1.234.567"))
    b = crear(almacen, personas["entidad_b"], documento=("cc", "0001234567"), telefono="3009998888")
    c = crear(almacen, personas["entidad_b"], documento=("CE", "1234567"), telefono="3009997777")
    sa, sb, sc = (fila_cruda(almacen, f["id"])["seudonimo_documento"] for f in (a, b, c))
    assert sa == sb and sa != sc


# ================================ CA-17 el teléfono: cifrado, índice ciego y descifrado

def test_el_telefono_no_esta_en_claro_y_su_indice_usa_una_llave_distinta_de_la_del_documento(almacen, personas):
    fila = crear(almacen, personas["entidad_a"])
    cruda = fila_cruda(almacen, fila["id"])
    assert b"3001234567" not in cruda["contacto_cifrado"] and NOMBRE.encode() not in cruda["contacto_cifrado"]
    activa, llaves = configuracion.llaves("indice_ciego")
    esperado = hmac_independiente(llaves[activa], b"traza/indice-ciego", b"telefono", b"3001234567")
    assert cruda["telefono_indice_ciego"] == esperado
    assert cruda["telefono_version_indice"] == activa
    llave_documento = configuracion.llaves("seudonimo")[1][configuracion.llaves("seudonimo")[0]]
    assert llave_documento != llaves[activa]
    assert cruda["telefono_indice_ciego"] != hmac_independiente(
        llave_documento, b"traza/indice-ciego", b"telefono", b"3001234567")


def test_la_configuracion_rechaza_una_llave_repetida_entre_bloques(escribir_config):
    cfg = copy.deepcopy(get_config())
    cfg["seguridad"]["indice_ciego"]["llaves"]["1"] = cfg["seguridad"]["seudonimo"]["llaves"]["1"]
    secreto = cfg["seguridad"]["seudonimo"]["llaves"]["1"]
    with pytest.raises(ConfigInvalida) as err:
        configuracion.validar(cfg)
    assert "seguridad.indice_ciego.llaves.1 (repite seguridad.seudonimo.llaves.1)" in err.value.invalidas
    assert secreto not in str(err.value)
    configuracion.validar(copy.deepcopy(get_config()))  # la configuración de prueba, con llaves propias, es válida


def test_se_busca_por_telefono_con_el_indice_sin_descifrar_nada(almacen, personas):
    fila = crear(almacen, personas["entidad_a"])
    crear(almacen, personas["entidad_a"], documento=("CC", "7654321"), telefono="3112223344")
    with almacen.sesion(personas["entidad_a"]) as s:
        for escrito in ("3001234567", "+57 300 123 4567", "573001234567", "300-123-4567"):
            assert contrato.buscar_beneficiario_por_telefono(s, escrito)["id"] == fila["id"]
        assert contrato.buscar_beneficiario_por_telefono(s, "3000000000") is None
        encontrado = contrato.buscar_beneficiario_por_telefono(s, "3001234567")
        assert not set(esquema.tabla("beneficiario").sensibles) & set(esquema.proyectar("beneficiario", encontrado))
    with almacen.sesion(personas["entidad_b"]) as s:  # otra organización: no ve ese teléfono
        assert contrato.buscar_beneficiario_por_telefono(s, "3001234567") is None


def test_el_indice_del_telefono_tambien_se_busca_con_la_llave_anterior_tras_rotarla(almacen, personas, escribir_config):
    fila = crear(almacen, personas["entidad_a"])
    nueva = copy.deepcopy(get_config())
    nueva["seguridad"]["indice_ciego"]["llaves"]["2"] = base64.b64encode(uuid.uuid4().bytes * 2).decode()
    nueva["seguridad"]["indice_ciego"]["version_activa"] = 2
    escribir_config(nueva)
    with almacen.sesion(personas["entidad_a"]) as s:
        assert contrato.buscar_beneficiario_por_telefono(s, "3001234567")["id"] == fila["id"]


# --- quién descifra el contacto (matriz de acceso) y qué queda en la auditoría

def test_el_contacto_se_descifra_solo_para_quien_la_matriz_permite(almacen, personas, consulta_a):
    comerciante = Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "comerciante")
    otro_comerciante = Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "comerciante")
    fila = crear(almacen, personas["entidad_a"], usuario_id=comerciante.usuario_id)
    esperado = {"nombre": NOMBRE, "telefono": TELEFONO}

    for claims in (personas["entidad_a"], personas["admin_a"], consulta_a, comerciante):
        with almacen.sesion(claims) as s:
            assert contrato.consultar_contacto(s, fila["id"]) == esperado, claims.rol

    for claims in (personas["entidad_b"], otro_comerciante):  # existe, pero no es suyo
        with pytest.raises(NoEncontrado):
            with almacen.sesion(claims) as s:
                contrato.consultar_contacto(s, fila["id"])
    for claims in (personas["entregador_a"], Claims()):  # el entregador y el visitante no lo consultan
        with pytest.raises(Prohibido):
            with almacen.sesion(claims) as s:
                contrato.consultar_contacto(s, fila["id"])


def test_un_beneficiario_que_no_existe_y_uno_ajeno_reciben_la_misma_respuesta(almacen, personas):
    fila = crear(almacen, personas["entidad_a"])
    mensajes = set()
    for objetivo in (fila["id"], str(uuid.uuid4()), "no-es-un-uuid"):
        with pytest.raises(NoEncontrado) as err:
            with almacen.sesion(personas["entidad_b"]) as s:
                contrato.consultar_contacto(s, objetivo)
        mensajes.add((type(err.value), str(err.value)))
    assert len(mensajes) == 1


def test_cada_consulta_queda_en_la_auditoria_sin_copiar_el_dato(almacen, personas):
    fila = crear(almacen, personas["entidad_a"])
    antes = datetime.now(timezone.utc)
    with almacen.sesion(personas["entidad_a"]) as s:
        contrato.consultar_contacto(s, fila["id"])
    despues = datetime.now(timezone.utc)
    entradas = [a for a in auditoria(almacen, personas["admin_a"]) if a["accion"] == "beneficiario.contacto_consultado"]
    assert len(entradas) == 1
    entrada = entradas[0]
    assert entrada["usuario_id"] == str(personas["entidad_a"].usuario_id)
    assert entrada["organizacion_id"] == str(personas["entidad_a"].organizacion_id)
    assert entrada["rol"] == "entidad"
    assert entrada["entidad"] == "beneficiario" and entrada["entidad_id"] == fila["id"]
    momento = datetime.fromisoformat(entrada["ocurrido_en"])
    assert momento.tzinfo is not None and antes - timedelta(seconds=1) <= momento <= despues + timedelta(seconds=1)
    # Qué campos se consultaron sí; su contenido, nunca.
    assert entrada["detalle"] == {"campos": ["nombre", "telefono"], "motivo": "consulta"}
    toda = json.dumps(auditoria(almacen, personas["admin_a"]))
    for claro in ("3001234567", NOMBRE, "1234567"):
        assert claro not in toda


def test_tambien_se_audita_cuando_consulta_el_comerciante_o_quien_solo_lee(almacen, personas, consulta_a):
    comerciante = Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "comerciante")
    fila = crear(almacen, personas["entidad_a"], usuario_id=comerciante.usuario_id)
    for claims in (comerciante, consulta_a):
        with almacen.sesion(claims) as s:
            contrato.consultar_contacto(s, fila["id"])
    roles = [a["rol"] for a in auditoria(almacen, personas["admin_a"]) if a["accion"] == "beneficiario.contacto_consultado"]
    assert roles == ["comerciante", "consulta"]


def test_si_no_se_puede_escribir_la_auditoria_no_se_entrega_el_contacto(almacen, personas, monkeypatch):
    fila = crear(almacen, personas["entidad_a"])

    def sin_auditoria(self, accion, entidad, entidad_id=None, detalle=None):
        raise ErrorDeDatos("no se pudo escribir la bitácora")

    monkeypatch.setattr(RepositorioBase, "auditar", sin_auditoria)
    entregado = None
    with pytest.raises(ErrorDeDatos):
        with almacen.sesion(personas["entidad_a"]) as s:
            entregado = contrato.consultar_contacto(s, fila["id"])
    assert entregado is None


def test_un_contacto_copiado_a_otra_persona_no_se_puede_descifrar(almacen, personas):
    ana = crear(almacen, personas["entidad_a"], nombre="Ana (FICTICIO)", telefono="3001111111")
    luis = crear(almacen, personas["entidad_a"], documento=("CC", "7654321"), nombre="Luis (FICTICIO)", telefono="3002222222")
    with almacen.sesion(personas["entidad_a"]) as s:
        blob_de_ana = s.repo("identidad").obtener("beneficiario", ana["id"])["contacto_cifrado"]
        s.repo("identidad").actualizar("beneficiario", luis["id"], {"contacto_cifrado": blob_de_ana})
    with pytest.raises(CifradoInvalido):
        with almacen.sesion(personas["entidad_a"]) as s:
            contrato.consultar_contacto(s, luis["id"])
    with almacen.sesion(personas["entidad_a"]) as s:  # el de Ana sigue bien
        assert contrato.consultar_contacto(s, ana["id"])["telefono"] == "3001111111"


def test_lo_que_no_es_contacto_no_sale_aunque_algun_flujo_lo_haya_guardado_dentro(almacen, personas):
    fila = crear(almacen, personas["entidad_a"], extra={"clave_hash": "scrypt$v1$secreto", "telefono_indice_ciego": "xyz", "ciudad": "Cali"})
    with almacen.sesion(personas["entidad_a"]) as s:
        contacto = contrato.consultar_contacto(s, fila["id"])
    assert contacto == {"nombre": NOMBRE, "telefono": TELEFONO, "ciudad": "Cali"}


def test_un_beneficiario_sin_contacto_devuelve_vacio(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s:
        fila = contrato.crear_beneficiario(
            s, tipo_documento="CC", numero_documento="7654321", contacto={}, aviso_version=VERSION_AVISO)
        assert contrato.consultar_contacto(s, fila["id"]) == {}
    assert fila_cruda(almacen, fila["id"])["contacto_cifrado"] is None


@pytest.mark.parametrize("tipo,numero,telefono", [("CC", "12", "3001234567"), ("CC", "1234567", "12")])
def test_un_documento_o_un_telefono_mal_formados_son_valor_invalido_y_no_guardan_nada(almacen, personas, tipo, numero, telefono):
    antes = conteos(almacen, personas["admin_a"])
    with pytest.raises(ValorInvalido):
        crear(almacen, personas["entidad_a"], documento=(tipo, numero), telefono=telefono)
    assert conteos(almacen, personas["admin_a"]) == antes


# ================================================== CL-6 varias versiones de la llave

def _rotar_llave_de_documentos(escribir_config) -> int:
    nueva = copy.deepcopy(get_config())
    nueva["seguridad"]["seudonimo"]["llaves"]["2"] = base64.b64encode(uuid.uuid4().bytes * 2).decode()
    nueva["seguridad"]["seudonimo"]["version_activa"] = 2
    escribir_config(nueva)
    return 2


def test_tras_rotar_la_llave_se_encuentra_con_la_version_guardada_y_se_recalcula_con_la_vigente(almacen, personas, escribir_config):
    fila = crear(almacen, personas["entidad_a"])
    assert fila_cruda(almacen, fila["id"])["version_llave"] == 1
    _rotar_llave_de_documentos(escribir_config)

    with almacen.sesion(personas["entidad_a"]) as s:
        encontrada = contrato.buscar_beneficiario_por_documento(s, "CC", "1.234.567")
    assert encontrada["id"] == fila["id"]
    cruda = fila_cruda(almacen, fila["id"])
    assert cruda["version_llave"] == 2
    assert cruda["seudonimo_documento"] == seudonimo.seudonimo_documento("CC", "1234567", version=2)[0]
    recalculos = [a for a in auditoria(almacen, personas["admin_a"]) if a["accion"] == "beneficiario.seudonimo_recalculado"]
    assert [(r["entidad_id"], r["detalle"]) for r in recalculos] == [(fila["id"], {"version_anterior": 1, "version_nueva": 2})]

    with almacen.sesion(personas["entidad_a"]) as s:  # ya con la llave vigente: se encuentra igual y no se recalcula otra vez
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "1234567")["id"] == fila["id"]
    assert len([a for a in auditoria(almacen, personas["admin_a"]) if a["accion"] == "beneficiario.seudonimo_recalculado"]) == 1


def test_quien_solo_lee_o_es_de_otra_organizacion_encuentra_pero_no_recalcula(almacen, personas, consulta_a, escribir_config):
    fila = crear(almacen, personas["entidad_a"])
    _rotar_llave_de_documentos(escribir_config)
    with almacen.sesion(consulta_a) as s:
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "1234567")["id"] == fila["id"]
    with almacen.sesion(personas["entidad_b"]) as s:
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "1234567") is None
    assert fila_cruda(almacen, fila["id"])["version_llave"] == 1


def test_cada_seudonimo_se_compara_con_la_llave_de_la_version_que_guarda(almacen, personas, escribir_config):
    _rotar_llave_de_documentos(escribir_config)
    # Un registro que dice guardar la versión 1 pero trae el valor de la 2 no es de ese documento.
    valor_v2 = seudonimo.seudonimo_documento("CC", "1234567", version=2)[0]
    with almacen.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").insertar("beneficiario", {"seudonimo_documento": valor_v2, "version_llave": 1})
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "1234567") is None
        contrafigura = s.repo("identidad").listar("beneficiario", filtros={"seudonimo_documento": valor_v2})[0]
        s.repo("identidad").actualizar("beneficiario", contrafigura["id"], {"version_llave": 2})
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "1234567")["id"] == contrafigura["id"]


def test_un_documento_mal_formado_en_la_busqueda_es_valor_invalido(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s:
        with pytest.raises(ValorInvalido):
            contrato.buscar_beneficiario_por_documento(s, "CC", "12")
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "999999999") is None


def test_un_beneficiario_anulado_no_se_encuentra_por_documento(almacen, personas):
    fila = crear(almacen, personas["entidad_a"])
    with almacen.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("beneficiario", fila["id"], "registro duplicado")
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "1234567") is None


# ============================================ CL-7 la API no arranca sin las llaves

@pytest.mark.parametrize("bloque", ["seudonimo", "cifrado", "indice_ciego"])
def test_si_falta_una_llave_de_datos_personales_la_api_no_arranca_y_nombra_solo_la_clave(escribir_config, bloque):
    cfg = copy.deepcopy(get_config())
    secretos = [v for b in cfg["seguridad"].values() if isinstance(b, dict) for v in b.get("llaves", {}).values()]
    del cfg["seguridad"][bloque]
    escribir_config(cfg)
    with pytest.raises(ConfigInvalida) as err:
        with TestClient(crear_app()):
            pass
    assert f"seguridad.{bloque}.llaves" in err.value.faltantes
    assert not any(secreto in str(err.value) for secreto in secretos)
    assert re.fullmatch(r"Faltan las claves: [\w., ]+", str(err.value))


# ================================================== la semilla ficticia

def test_la_semilla_trae_aceptaciones_y_el_indice_del_telefono_calculado_con_las_llaves_de_ejemplo(monkeypatch):
    monkeypatch.setenv("APPSETTINGS_PATH", str(SRC / "appsettings.example.json"))
    semilla = leer_semilla(DIR_SEMILLA)
    aviso = semilla["aviso_tratamiento"][0]
    assert base64.b64decode(aviso["hash_contenido"]) == hashlib.sha256(aviso["texto"].encode("utf-8")).digest()
    beneficiarios = semilla["beneficiario"]
    assert {a["beneficiario_id"] for a in semilla["aceptacion_aviso"]} == {b["id"] for b in beneficiarios}
    assert {a["aviso_version"] for a in semilla["aceptacion_aviso"]} == {aviso["version"]}
    con_indice = 0
    for fila in beneficiarios:
        if fila["contacto_cifrado"] is None:
            assert fila["telefono_indice_ciego"] is None and fila["telefono_version_indice"] is None
            continue
        telefono = json.loads(seudonimo.descifrar_campo(
            base64.b64decode(fila["contacto_cifrado"]), tabla="beneficiario", campo="contacto_cifrado",
            id_fila=fila["id"]))["telefono"]
        indice, version = seudonimo.indice_ciego("telefono", telefono)
        assert base64.b64decode(fila["telefono_indice_ciego"]) == indice
        assert fila["telefono_version_indice"] == version
        assert fila["telefono_indice_ciego"] != fila["seudonimo_documento"]
        con_indice += 1
    assert con_indice >= 3


def test_la_semilla_no_repite_una_persona_en_una_misma_organizacion(monkeypatch):
    """Lo exige el índice único de la base (una persona, un beneficiario vigente por organización)."""
    monkeypatch.setenv("APPSETTINGS_PATH", str(SRC / "appsettings.example.json"))
    vigentes = [(b["organizacion_id"], b["seudonimo_documento"]) for b in leer_semilla(DIR_SEMILLA)["beneficiario"]
                if b["anulado_en"] is None]
    assert len(vigentes) == len(set(vigentes))


# ======================================== el registro propio del comerciante (organización ciudadana)

def un_comerciante() -> Claims:
    """Quien se registra por su cuenta: su sesión no trae organización."""
    return Claims(uuid.uuid4(), None, "comerciante")


def aceptaciones_de(almacen, claims: Claims, beneficiario_id: str) -> list[dict]:
    with almacen.sesion(claims) as s:
        return s.repo("identidad").listar("aceptacion_aviso", filtros={"beneficiario_id": beneficiario_id})


def test_el_comerciante_sin_organizacion_guarda_su_registro_con_su_aceptacion(almacen, personas):
    """El flujo principal de CA-19: el registro propio entra a la organización ciudadana y su
    aceptación se guarda en la de su beneficiario, no en la de la sesión (que no tiene)."""
    yo = un_comerciante()
    recibidos = []
    eventos.suscribir(eventos.BeneficiarioRegistrado, lambda e, s: recibidos.append(e))
    fila = crear(almacen, yo)
    with almacen.sesion(yo) as s:
        ciudadana = s.organizacion_ciudadana()
        membresias = s.repo("identidad").listar("usuario_organizacion", filtros={"usuario_id": str(yo.usuario_id)})
    assert ciudadana is not None
    assert fila["organizacion_id"] == ciudadana and fila["usuario_id"] == str(yo.usuario_id)
    aceptaciones = aceptaciones_de(almacen, yo, fila["id"])
    assert [(a["organizacion_id"], a["aviso_version"]) for a in aceptaciones] == [(ciudadana, VERSION_AVISO)]
    assert [(m["organizacion_id"], m["rol"]) for m in membresias] == [(ciudadana, "comerciante")]
    assert [str(e.beneficiario_id) for e in recibidos] == [fila["id"]]
    with almacen.sesion(yo) as s:  # y lee su propio contacto, con su rastro
        assert contrato.consultar_contacto(s, fila["id"]) == {"nombre": NOMBRE, "telefono": TELEFONO}


def test_el_registro_propio_por_el_motor_del_registro_tambien_guarda_la_aceptacion(almacen):
    from app.modulos.registro import contrato as registro

    yo = un_comerciante()
    with almacen.sesion(yo) as s:
        creado = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="1234567",
            contacto={"nombre": NOMBRE, "telefono": TELEFONO},
            negocio={"nombre": "Local de prueba (FICTICIO)", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
    assert [a["aviso_version"] for a in aceptaciones_de(almacen, yo, creado["beneficiario_id"])] == [VERSION_AVISO]


def test_nadie_ve_la_aceptacion_de_un_registro_ciudadano_hasta_que_una_entidad_lo_toma(almacen, personas):
    yo = un_comerciante()
    fila = crear(almacen, yo)
    for quien in ("entidad_a", "entidad_b", "admin_a", "entregador_a"):
        assert aceptaciones_de(almacen, personas[quien], fila["id"]) == [], quien
    for quien in ("entidad_a", "entidad_b", "admin_a"):  # ni su contacto: para ellas, ese registro no existe
        with pytest.raises(NoEncontrado):
            with almacen.sesion(personas[quien]) as s:
                contrato.consultar_contacto(s, fila["id"])
    with almacen.sesion(personas["entidad_b"]) as s:
        contrato.tomar_registro(s, uuid.UUID(fila["id"]), "figura en nuestro archivo de diciembre (FICTICIO)")
    assert len(aceptaciones_de(almacen, personas["entidad_b"], fila["id"])) == 1  # quien lo tomó, sí
    with almacen.sesion(personas["entidad_b"]) as s:
        assert contrato.consultar_contacto(s, fila["id"])["telefono"] == TELEFONO
    assert aceptaciones_de(almacen, personas["entidad_a"], fila["id"]) == []  # la otra, sigue sin verlo


def test_un_comerciante_no_registra_a_nombre_de_otro_ni_acepta_por_otra_persona(almacen, personas):
    yo, otro = un_comerciante(), un_comerciante()
    ajeno_de_entidad = crear(almacen, personas["entidad_a"], documento=("CC", "7654321"))
    ajeno_ciudadano = crear(almacen, otro, documento=("CC", "8765432"), telefono="3009990000")
    antes = conteos(almacen, personas["admin_a"])
    with pytest.raises(Prohibido):
        crear(almacen, yo, usuario_id=uuid.uuid4())
    with almacen.sesion(yo) as s:
        ciudadana = s.organizacion_ciudadana()
    ahora = datetime.now(timezone.utc)
    for organizacion, beneficiario in (
        (str(personas["entidad_a"].organizacion_id), ajeno_de_entidad["id"]),  # en una entidad
        (ciudadana, ajeno_ciudadano["id"]),  # en el registro ciudadano, pero de otra persona
    ):
        with pytest.raises(Prohibido):
            with almacen.sesion(yo) as s:
                s.repo("identidad").insertar("aceptacion_aviso", {
                    "organizacion_id": organizacion, "beneficiario_id": beneficiario,
                    "aviso_version": VERSION_AVISO, "aceptado_en": ahora})
    assert conteos(almacen, personas["admin_a"]) == antes
    assert aceptaciones_de(almacen, otro, ajeno_ciudadano["id"]) != []


def test_quien_se_registra_por_su_cuenta_no_cambia_ni_anula_su_aceptacion(almacen):
    yo = un_comerciante()
    fila = crear(almacen, yo)
    aceptacion = aceptaciones_de(almacen, yo, fila["id"])[0]
    with pytest.raises(Prohibido):
        with almacen.sesion(yo) as s:
            s.repo("identidad").anular("aceptacion_aviso", aceptacion["id"], "me arrepentí")
    assert aceptaciones_de(almacen, yo, fila["id"])[0]["anulado_en"] is None


# ============================ una persona, un beneficiario por organización (y el contrato de main)

def test_la_misma_persona_no_se_registra_dos_veces_en_la_misma_organizacion(almacen, personas):
    crear(almacen, personas["entidad_a"])
    antes = conteos(almacen, personas["admin_a"])
    for escrito in (("CC", "1.234.567"), ("cc", "0001234567")):
        with pytest.raises(Conflicto):
            crear(almacen, personas["entidad_a"], documento=escrito, telefono="3009991111")
    assert conteos(almacen, personas["admin_a"]) == antes
    crear(almacen, personas["entidad_b"])  # en otra organización sí es otro registro


def test_dos_comerciantes_no_registran_el_mismo_documento_en_el_registro_ciudadano(almacen, personas):
    """El segundo no ve al primero, así que lo para el índice único, no la búsqueda previa."""
    crear(almacen, un_comerciante())
    antes = conteos(almacen, personas["admin_a"])
    with pytest.raises(Conflicto):
        crear(almacen, un_comerciante(), telefono="3009991111")
    assert conteos(almacen, personas["admin_a"]) == antes


def test_el_indice_unico_cubre_la_carrera_la_llave_nueva_y_se_libera_al_anular(almacen, personas, escribir_config):
    fila = crear(almacen, personas["entidad_a"])
    cruda = fila_cruda(almacen, fila["id"])
    with pytest.raises(Conflicto):  # lo que dos registros simultáneos dejarían pasar a la búsqueda previa
        with almacen.sesion(personas["entidad_a"]) as s:
            s.repo("identidad").insertar("beneficiario", {
                "seudonimo_documento": cruda["seudonimo_documento"], "version_llave": cruda["version_llave"]})
    _rotar_llave_de_documentos(escribir_config)
    with pytest.raises(Conflicto):  # con la llave nueva sigue siendo la misma persona
        crear(almacen, personas["entidad_a"], telefono="3009991111")
    with almacen.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("beneficiario", fila["id"], "registro duplicado")
    nueva = crear(almacen, personas["entidad_a"], telefono="3009991111")
    assert nueva["id"] != fila["id"]


def test_un_registro_ciudadano_tomado_no_hace_conflicto_con_el_padron_propio(almacen, personas):
    yo = un_comerciante()
    ciudadano = crear(almacen, yo)
    with almacen.sesion(personas["entidad_a"]) as s:
        contrato.tomar_registro(s, uuid.UUID(ciudadano["id"]), "lo conocemos del censo (FICTICIO)")
    propio = crear(almacen, personas["entidad_a"], telefono="3009991111")  # el mismo documento, en su padrón
    with almacen.sesion(personas["entidad_a"]) as s:
        encontrado = contrato.buscar_beneficiario_por_documento(s, *DOCUMENTO)
    assert encontrado is not None and encontrado["id"] == propio["id"]  # primero el de su organización


@pytest.mark.xfail(
    reason="registro/motor.py publica BeneficiarioRegistrado después de crear_beneficiario, que ya lo publica: "
           "el PR de integración del carril 3 quita el eventos.publicar del motor y este xfail.",
    strict=False,
)
def test_el_registro_con_el_contrato_real_publica_un_solo_evento(almacen, personas):
    from app.modulos.registro import motor

    from .test_registro import _borrador_valido

    recibidos = []
    eventos.suscribir(eventos.BeneficiarioRegistrado, lambda e, s: recibidos.append(e))
    with almacen.sesion(personas["entidad_a"]) as s:
        resultado, errores = motor.confirmar_registro(s, _borrador_valido())
    assert resultado is not None and not errores
    assert [str(e.beneficiario_id) for e in recibidos] == [resultado.beneficiario_id]


# ============================================ CA-14 el teléfono del enlace de acceso también se audita

def test_emitir_el_enlace_deja_la_consulta_del_telefono_en_la_auditoria_sin_copiarlo(almacen, personas):
    usuario = uuid.uuid4()
    with almacen.sesion(personas["admin_a"]) as s:
        s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": str(usuario), "organizacion_id": str(personas["admin_a"].organizacion_id),
            "rol": "comerciante", "nombre_visible": "Rosa (FICTICIO)"})
    fila = crear(almacen, personas["entidad_a"], usuario_id=usuario)
    with almacen.sesion(personas["entidad_a"]) as s:
        enlace = contrato.emitir_enlace_de_acceso(s, usuario_id=usuario)
    assert enlace.telefono == TELEFONO
    entradas = [a for a in auditoria(almacen, personas["admin_a"]) if a["accion"] == "beneficiario.contacto_consultado"]
    assert [(e["entidad_id"], e["rol"], e["detalle"]) for e in entradas] == [
        (fila["id"], "entidad", {"campos": ["nombre", "telefono"], "motivo": "enlace_de_acceso"})]
    assert any(a["accion"] == "acceso.enlace_emitido" for a in auditoria(almacen, personas["admin_a"]))
    toda = json.dumps(auditoria(almacen, personas["admin_a"]))
    for claro in ("3001234567", NOMBRE):
        assert claro not in toda


def test_si_no_se_puede_auditar_el_telefono_no_se_emite_el_enlace(almacen, personas, monkeypatch):
    usuario = uuid.uuid4()
    with almacen.sesion(personas["admin_a"]) as s:
        s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": str(usuario), "organizacion_id": str(personas["admin_a"].organizacion_id),
            "rol": "comerciante", "nombre_visible": "Rosa (FICTICIO)"})
    crear(almacen, personas["entidad_a"], usuario_id=usuario)

    def sin_auditoria(self, accion, entidad, entidad_id=None, detalle=None):
        raise ErrorDeDatos("no se pudo escribir la bitácora")

    monkeypatch.setattr(RepositorioBase, "auditar", sin_auditoria)
    with pytest.raises(ErrorDeDatos):
        with almacen.sesion(personas["entidad_a"]) as s:
            contrato.emitir_enlace_de_acceso(s, usuario_id=usuario)


def test_solo_nucleo_contacto_descifra_el_contacto_cifrado():
    """Todo descifrado del contacto pasa por `nucleo.contacto.leer_contacto`, que deja la auditoría.
    Si otro archivo necesita descifrar un contacto, usa esa función en vez de agregarse aquí. Se
    vigilan los archivos que llaman a `descifrar_campo` y nombran la columna `contacto_cifrado`
    (el QR descifra otra columna y no cuenta)."""
    llaman = set()
    for ruta in (SRC / "app").rglob("*.py"):
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        descifra = any(
            isinstance(n, ast.Call) and (
                (isinstance(n.func, ast.Attribute) and n.func.attr == "descifrar_campo")
                or (isinstance(n.func, ast.Name) and n.func.id == "descifrar_campo"))
            for n in ast.walk(arbol))
        nombra = any(isinstance(n, ast.Constant) and n.value == "contacto_cifrado" for n in ast.walk(arbol))
        if descifra and nombra:
            llaman.add(ruta.relative_to(SRC / "app").as_posix())
    # Conciliación descifra el contacto en memoria para comparar teléfonos y nombres entre registros
    # (no es una consulta de una persona sobre un beneficiario): queda como excepción conocida y
    # pendiente de decisión (ver el PR). Cualquier otro archivo que aparezca falla aquí.
    assert llaman == {"nucleo/contacto.py", "modulos/conciliacion/contrato.py"}


# ======================================= la anulación cierra el acceso al contacto (CL-5)

def test_un_beneficiario_anulado_ya_no_entrega_su_contacto(almacen, personas):
    comerciante = Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "comerciante")
    fila = crear(almacen, personas["entidad_a"], usuario_id=comerciante.usuario_id)
    with almacen.sesion(personas["entidad_a"]) as s:
        assert contrato.consultar_contacto(s, fila["id"])["telefono"] == TELEFONO
        s.repo("identidad").anular("beneficiario", fila["id"], "solicitud del titular (FICTICIO)")
    consultas = len([a for a in auditoria(almacen, personas["admin_a"]) if a["accion"] == "beneficiario.contacto_consultado"])
    respuestas = set()
    for claims in (personas["entidad_a"], personas["admin_a"], comerciante):
        with pytest.raises(NoEncontrado) as err:
            with almacen.sesion(claims) as s:
                contrato.consultar_contacto(s, fila["id"])
        respuestas.add(str(err.value))
    with pytest.raises(NoEncontrado) as inexistente:
        with almacen.sesion(personas["entidad_a"]) as s:
            contrato.consultar_contacto(s, str(uuid.uuid4()))
    assert respuestas == {str(inexistente.value)}  # igual que uno que no existe
    # No se descifró nada más, y la fila sigue guardada para la auditoría.
    assert len([a for a in auditoria(almacen, personas["admin_a"]) if a["accion"] == "beneficiario.contacto_consultado"]) == consultas
    assert fila_cruda(almacen, fila["id"])["contacto_cifrado"] is not None


# ========================================== el teléfono no se adivina (CA-17)

def test_dos_beneficiarios_con_el_mismo_telefono_no_se_confunden(almacen, personas):
    a = crear(almacen, personas["entidad_a"], documento=("CC", "1111111"), telefono="3005550000")
    b = crear(almacen, personas["entidad_a"], documento=("CC", "2222222"), telefono="3005550000")
    antes = conteos(almacen, personas["admin_a"])
    with almacen.sesion(personas["entidad_a"]) as s:
        with pytest.raises(TelefonoAmbiguo):
            contrato.buscar_beneficiario_por_telefono(s, "300 555 0000")
        # el documento sigue identificando a cada uno
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "1111111")["id"] == a["id"]
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "2222222")["id"] == b["id"]
        s.repo("identidad").anular("beneficiario", b["id"], "registro duplicado")
        assert contrato.buscar_beneficiario_por_telefono(s, "3005550000")["id"] == a["id"]
    assert conteos(almacen, personas["admin_a"])["beneficiario"] == antes["beneficiario"]


def test_con_el_telefono_repetido_en_una_registro_tomado_se_prefiere_el_de_la_propia_organizacion(almacen, personas):
    ciudadano = crear(almacen, un_comerciante(), documento=("CC", "2222222"), telefono="3005550000")
    propio = crear(almacen, personas["entidad_a"], documento=("CC", "1111111"), telefono="3005550000")
    with almacen.sesion(personas["entidad_a"]) as s:
        contrato.tomar_registro(s, uuid.UUID(ciudadano["id"]), "lo conocemos del censo (FICTICIO)")
        assert contrato.buscar_beneficiario_por_telefono(s, "3005550000")["id"] == propio["id"]


def test_el_indice_del_telefono_se_compara_con_la_version_que_guarda(almacen, personas, escribir_config):
    nueva = copy.deepcopy(get_config())
    nueva["seguridad"]["indice_ciego"]["llaves"]["2"] = base64.b64encode(uuid.uuid4().bytes * 2).decode()
    nueva["seguridad"]["indice_ciego"]["version_activa"] = 2
    escribir_config(nueva)
    valor_v2 = seudonimo.indice_ciego("telefono", "3001234567", version=2)[0]
    with almacen.sesion(personas["entidad_a"]) as s:
        falsa = s.repo("identidad").insertar("beneficiario", {
            "seudonimo_documento": os.urandom(32), "version_llave": 1,
            "telefono_indice_ciego": valor_v2, "telefono_version_indice": 1})  # dice v1, trae el valor de v2
        assert contrato.buscar_beneficiario_por_telefono(s, "3001234567") is None
        s.repo("identidad").actualizar("beneficiario", falsa["id"], {"telefono_version_indice": 2})
        assert contrato.buscar_beneficiario_por_telefono(s, "3001234567")["id"] == falsa["id"]


# ============================================== CL-6 no se baja la versión y el comerciante recalcula

def test_una_busqueda_no_baja_la_version_de_la_llave_si_la_configuracion_vuelve_atras(almacen, personas, escribir_config):
    _rotar_llave_de_documentos(escribir_config)
    fila = crear(almacen, personas["entidad_a"])
    assert fila_cruda(almacen, fila["id"])["version_llave"] == 2
    atras = copy.deepcopy(get_config())
    atras["seguridad"]["seudonimo"]["version_activa"] = 1  # se conservan las dos llaves, se vuelve a la primera
    escribir_config(atras)
    antes = fila_cruda(almacen, fila["id"])
    with almacen.sesion(personas["entidad_a"]) as s:
        assert contrato.buscar_beneficiario_por_documento(s, *DOCUMENTO)["id"] == fila["id"]
    assert fila_cruda(almacen, fila["id"]) == antes
    assert not [a for a in auditoria(almacen, personas["admin_a"]) if a["accion"] == "beneficiario.seudonimo_recalculado"]


def test_el_comerciante_que_presenta_su_documento_recalcula_su_propio_seudonimo(almacen, personas, escribir_config):
    yo, otro = un_comerciante(), un_comerciante()
    mia = crear(almacen, yo)
    ajena = crear(almacen, otro, documento=("CC", "7654321"), telefono="3009990000")
    _rotar_llave_de_documentos(escribir_config)
    with almacen.sesion(yo) as s:
        assert contrato.buscar_beneficiario_por_documento(s, *DOCUMENTO)["id"] == mia["id"]
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "7654321") is None  # la ajena no la ve
    cruda = fila_cruda(almacen, mia["id"])
    assert cruda["version_llave"] == 2
    assert cruda["seudonimo_documento"] == seudonimo.seudonimo_documento("CC", "1234567", version=2)[0]
    assert fila_cruda(almacen, ajena["id"])["version_llave"] == 1
    with almacen.sesion(yo) as s:  # con la llave nueva se sigue encontrando
        assert contrato.buscar_beneficiario_por_documento(s, "CC", "1.234.567")["id"] == mia["id"]


def test_el_comerciante_solo_puede_recalcular_el_seudonimo_y_hacia_una_version_mayor(almacen, personas):
    yo = un_comerciante()
    mia = crear(almacen, yo)
    nuevo = os.urandom(32)
    for cambio in (
        {"version_llave": 2},  # sube la versión sin cambiar el seudónimo: no es un recálculo
        {"seudonimo_documento": nuevo},  # cambia el seudónimo sin subir la versión
        {"seudonimo_documento": nuevo, "version_llave": 2, "contacto_cifrado": None},  # y toca otra columna
    ):
        with pytest.raises((Prohibido, ValorInvalido)):
            with almacen.sesion(yo) as s:
                s.repo("identidad").actualizar("beneficiario", mia["id"], cambio)
    with almacen.sesion(yo) as s:
        s.repo("identidad").actualizar("beneficiario", mia["id"], {"seudonimo_documento": nuevo, "version_llave": 2})
    with pytest.raises(Prohibido):  # y no la baja
        with almacen.sesion(yo) as s:
            s.repo("identidad").actualizar("beneficiario", mia["id"], {"seudonimo_documento": os.urandom(32), "version_llave": 1})


# ---------------------------------------- las barreras de la base que son propias de PostgreSQL

def _intento(almacen_pg, claims, sentencia: str, parametros: tuple = ()) -> None:
    with db.transaccion(claims, pool=almacen_pg._pool) as conn:
        conn.execute(sentencia, parametros)


def test_la_base_no_deja_firmar_una_anulacion_con_otro_nombre_ni_reescribir_la_aceptacion(almacen_pg, personas):
    fila = crear(almacen_pg, personas["entidad_a"])
    entidad = personas["entidad_a"]
    anular = ("UPDATE traza.aceptacion_aviso SET anulado_en = now(), anulado_por = %s, anulado_motivo = 'prueba'"
              " WHERE beneficiario_id = %s")
    with pytest.raises(errors.InsufficientPrivilege):  # firmada con el nombre de otra persona
        _intento(almacen_pg, entidad, anular, (str(uuid.uuid4()), fila["id"]))
    for cambio in ("id = gen_random_uuid()", "creado_en = creado_en - interval '1 day'"):
        with pytest.raises(errors.RestrictViolation):
            _intento(almacen_pg, entidad, f"UPDATE traza.aceptacion_aviso SET {cambio} WHERE beneficiario_id = %s", (fila["id"],))
    _intento(almacen_pg, entidad, anular, (str(entidad.usuario_id), fila["id"]))  # con su propio nombre, sí
    with almacen_pg._base.admin() as conn:
        assert conn.execute("SELECT anulado_por FROM traza.aceptacion_aviso WHERE beneficiario_id = %s",
                            (fila["id"],)).fetchone()[0] == entidad.usuario_id
    for reescritura in ("anulado_motivo = 'otro motivo'", "anulado_por = %s", "anulado_en = NULL, anulado_por = NULL, anulado_motivo = NULL"):
        parametros = (str(entidad.usuario_id), fila["id"]) if "%s" in reescritura else (fila["id"],)
        with pytest.raises(errors.RestrictViolation):  # lo anulado no se reescribe ni se desanula
            _intento(almacen_pg, entidad, f"UPDATE traza.aceptacion_aviso SET {reescritura} WHERE beneficiario_id = %s", parametros)


def test_la_base_acota_al_comerciante_a_recalcular_su_seudonimo(almacen_pg):
    yo = un_comerciante()
    mia = crear(almacen_pg, yo)
    base = "UPDATE traza.beneficiario SET {} WHERE id = %s"
    for cambio, parametros in (
        ("version_llave = 2", ()),
        ("seudonimo_documento = %s", (os.urandom(32),)),
        ("seudonimo_documento = %s, version_llave = 2, contacto_cifrado = NULL", (os.urandom(32),)),
        ("usuario_id = %s", (str(uuid.uuid4()),)),
    ):
        with pytest.raises((errors.InsufficientPrivilege, errors.RestrictViolation)):
            _intento(almacen_pg, yo, base.format(cambio), (*parametros, mia["id"]))
    _intento(almacen_pg, yo, base.format("seudonimo_documento = %s, version_llave = 2"), (os.urandom(32), mia["id"]))
    with pytest.raises(errors.InsufficientPrivilege):  # y no baja de versión
        _intento(almacen_pg, yo, base.format("seudonimo_documento = %s, version_llave = 1"), (os.urandom(32), mia["id"]))


def test_la_base_tiene_el_indice_unico_de_una_persona_por_organizacion(almacen_pg, personas):
    fila = crear(almacen_pg, personas["entidad_a"])
    cruda = fila_cruda(almacen_pg, fila["id"])
    with pytest.raises(errors.UniqueViolation):
        with almacen_pg._base.admin() as conn:  # ni siquiera el administrador de la base lo salta
            conn.execute(
                "INSERT INTO traza.beneficiario (organizacion_id, seudonimo_documento, version_llave)"
                " VALUES (%s, %s, 1)", (cruda["organizacion_id"], cruda["seudonimo_documento"]))
