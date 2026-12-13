"""Tabla del QR opaco y su resolución con permisos propios (pedido de #24 a #12; #12 CA-18).

Contra los dos backends. El comerciante ve, crea y revoca solo el QR de su beneficiario;
entidad, consulta, entregador y ciudadanía ven cero filas; el entregador resuelve un código
vigente y recibe solo el id del beneficiario.
"""

from __future__ import annotations

import base64
import re
import uuid

import pytest
from psycopg import errors

from app.nucleo import datos, qr
from app.nucleo.claims import SIN_CLAIMS, Claims
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.datos.protocolo import Conflicto, Prohibido


@pytest.fixture(params=["json", "postgres"])
def almacen(request):
    if request.param == "json":
        nuevo = AlmacenJson()
    else:
        nuevo = AlmacenPostgres(pool=request.getfixturevalue("base_pg").pool)
    datos.reiniciar(nuevo)
    yield nuevo


def _juan(ids) -> str:
    return ids.juan


def emitir(almacen, claims: Claims, beneficiario_id: str, org: str) -> tuple[str, str]:
    """Emite un QR como lo hará registro (#24): anula el vigente y crea uno nuevo. Devuelve (código, fila)."""
    codigo = qr.nuevo_codigo()
    fila_id = str(uuid.uuid4())
    huella, version = qr.huella(codigo)
    with almacen.sesion(claims) as s:
        repo = s.repo("registro")
        for vigente in repo.listar("identificador_qr", filtros={"beneficiario_id": beneficiario_id}):
            repo.anular("identificador_qr", vigente["id"], "reemplazado por uno nuevo")
        repo.insertar("identificador_qr", {
            "id": fila_id, "organizacion_id": org, "beneficiario_id": beneficiario_id,
            "codigo_hmac": base64.b64encode(huella).decode(), "version_llave": version,
            "codigo_cifrado": base64.b64encode(qr.cifrar_codigo(codigo, fila_id)).decode(),
        })
    return codigo, fila_id


def resolver(almacen, claims: Claims, codigo: str) -> str | None:
    with almacen.sesion(claims) as s:
        return s.resolver_qr(qr.huellas_candidatas(codigo))


# ------------------------------------------------------------------- el código

def test_el_codigo_es_opaco_de_128_bits_en_base32():
    codigos = {qr.nuevo_codigo() for _ in range(200)}
    assert len(codigos) == 200
    assert all(re.fullmatch(r"[A-Z2-7]{26}", c) for c in codigos)
    c = next(iter(codigos))
    assert qr.normalizar(f"  {c.lower()} ") == c
    for malo in ("", "1" * 26, c[:-1], c + "A", "0" * 26, "Ñ" * 26, None):
        assert qr.normalizar(malo) is None
        assert qr.huellas_candidatas(malo) == []


def test_la_huella_y_el_cifrado_no_dejan_el_codigo_en_claro():
    codigo = qr.nuevo_codigo()
    huella, _ = qr.huella(codigo)
    blob = qr.cifrar_codigo(codigo, "fila-1")
    assert codigo.encode() not in huella and codigo.encode() not in blob
    assert qr.descifrar_codigo(blob, "fila-1") == codigo
    with pytest.raises(ValueError):
        qr.descifrar_codigo(blob, "otra-fila")  # atado a su fila


# ------------------------------------------------------------- quién ve el QR

def test_el_comerciante_ve_su_qr_y_nadie_mas(almacen, personas, ids):
    emitir(almacen, personas["comerciante_a"], _juan(ids), ids.org_a)
    with almacen.sesion(personas["comerciante_a"]) as s:
        propios = s.repo("registro").listar("identificador_qr")
    assert [f["beneficiario_id"] for f in propios] == [_juan(ids)]
    consulta = Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "consulta")
    for claims in (personas["entidad_a"], personas["admin_a"], personas["entidad_b"],
                   personas["entregador_a"], consulta, SIN_CLAIMS):
        with almacen.sesion(claims) as s:
            assert s.repo("registro").listar("identificador_qr", incluir_anuladas=True) == []


def test_nadie_mas_crea_ni_revoca_un_qr(almacen, personas, ids):
    _, fila = emitir(almacen, personas["comerciante_a"], _juan(ids), ids.org_a)
    for quien in ("entidad_a", "admin_a", "entregador_a"):
        with pytest.raises(Prohibido):
            emitir(almacen, personas[quien], _juan(ids), ids.org_a)
    with almacen.sesion(personas["comerciante_a"]) as s:
        assert s.repo("registro").obtener("identificador_qr", fila)["anulado_en"] is None


def test_el_comerciante_no_crea_el_qr_de_otro_beneficiario(almacen, personas, ids):
    with pytest.raises(Prohibido):
        emitir(almacen, personas["comerciante_a"], ids.marta, ids.org_a)


def test_un_solo_qr_vigente_por_beneficiario(almacen, personas, ids):
    codigo1, fila1 = emitir(almacen, personas["comerciante_a"], _juan(ids), ids.org_a)
    codigo2, _ = emitir(almacen, personas["comerciante_a"], _juan(ids), ids.org_a)
    with almacen.sesion(personas["comerciante_a"]) as s:
        repo = s.repo("registro")
        assert len(repo.listar("identificador_qr")) == 1
        anterior = repo.obtener("identificador_qr", fila1)
        assert anterior["anulado_en"] and anterior["anulado_motivo"]  # el revocado sigue con su rastro
        # Sin anular el vigente, un segundo QR choca con el índice único.
        huella, version = qr.huella(qr.nuevo_codigo())
        with pytest.raises(Conflicto):
            repo.insertar("identificador_qr", {
                "organizacion_id": ids.org_a, "beneficiario_id": _juan(ids),
                "codigo_hmac": base64.b64encode(huella).decode(), "version_llave": version,
                "codigo_cifrado": base64.b64encode(b"x" * 40).decode(),
            })
    assert resolver(almacen, personas["entregador_a"], codigo1) is None
    assert resolver(almacen, personas["entregador_a"], codigo2) == _juan(ids)


# -------------------------------------------------------------- resolución

def test_el_entregador_resuelve_un_qr_vigente_y_nadie_mas(almacen, personas, ids):
    codigo, _ = emitir(almacen, personas["comerciante_a"], _juan(ids), ids.org_a)
    assert resolver(almacen, personas["entregador_a"], codigo) == _juan(ids)
    consulta = Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "consulta")
    for claims in (personas["entidad_a"], personas["admin_a"], personas["entidad_b"], consulta,
                   personas["comerciante_a"], SIN_CLAIMS):
        assert resolver(almacen, claims, codigo) is None


def test_revocado_inexistente_y_mal_formado_dan_la_misma_respuesta(almacen, personas, ids):
    codigo, fila = emitir(almacen, personas["comerciante_a"], _juan(ids), ids.org_a)
    with almacen.sesion(personas["comerciante_a"]) as s:
        s.repo("registro").anular("identificador_qr", fila, "lo perdí")
    for c in (codigo, qr.nuevo_codigo(), "no-es-un-codigo"):
        assert resolver(almacen, personas["entregador_a"], c) is None


def test_anular_el_beneficiario_anula_su_qr(almacen, personas, ids):
    codigo, fila = emitir(almacen, personas["comerciante_a"], _juan(ids), ids.org_a)
    with almacen.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("beneficiario", _juan(ids), "registro duplicado")
    assert resolver(almacen, personas["entregador_a"], codigo) is None
    with almacen.sesion(personas["comerciante_a"]) as s:
        q = s.repo("registro").listar("identificador_qr", incluir_anuladas=True)
    del_registro = next(f for f in q if f["id"] == fila)
    assert del_registro["anulado_motivo"] == "se anuló el registro del beneficiario"
    assert del_registro["anulado_por"] == str(personas["entidad_a"].usuario_id)
    assert all(f["anulado_en"] for f in q), "ningún QR de Juan queda vigente"


def test_con_dos_versiones_de_llave_se_resuelve_el_codigo_viejo(almacen, personas, ids, escribir_config):
    codigo, _ = emitir(almacen, personas["comerciante_a"], _juan(ids), ids.org_a)
    from app.nucleo import configuracion
    from .conftest import config_de_prueba, llave_aleatoria

    actual = configuracion.get_config()["seguridad"]["indice_ciego"]["llaves"]
    nueva = config_de_prueba()
    nueva["seguridad"] = configuracion.get_config()["seguridad"]
    nueva["seguridad"]["indice_ciego"] = {"version_activa": 2, "llaves": {**actual, "2": llave_aleatoria(32)}}
    nueva["datos"] = configuracion.get_config()["datos"]
    escribir_config(nueva)
    assert resolver(almacen, personas["entregador_a"], codigo) == _juan(ids)


# ------------------------------------------------------------------ PostgreSQL

@pytest.mark.postgres
def test_en_la_base_no_queda_el_codigo_en_claro(base_pg, personas, ids):
    almacen = AlmacenPostgres(pool=base_pg.pool)
    datos.reiniciar(almacen)
    codigo, _ = emitir(almacen, personas["comerciante_a"], _juan(ids), ids.org_a)
    with base_pg.admin() as conn:
        texto = " ".join(r[0] for r in conn.execute("SELECT to_jsonb(q)::text FROM traza.identificador_qr q"))
    assert codigo not in texto and codigo.lower() not in texto


@pytest.mark.postgres
def test_la_aplicacion_no_lee_la_tabla_saltandose_la_politica(base_pg):
    with base_pg.conexion() as conn:
        with pytest.raises(errors.InsufficientPrivilege):
            conn.execute("SELECT count(*) FROM traza.identificador_qr")
        conn.execute("SET ROLE traza_aplicacion")
        conn.execute("SELECT set_config('traza.rol', 'entregador', false)")
        assert conn.execute("SELECT count(*) FROM traza.identificador_qr").fetchone()[0] == 0
