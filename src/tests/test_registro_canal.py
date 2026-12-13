"""Registro por canal conversacional (#23) con el motor único del registro web (#13)."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from app.modulos.registro import contrato as registro
from app.nucleo import datos
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import ValorInvalido

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

OBLIGATORIOS = {"nombre", "nombre_negocio", "ciudad", "barrio", "direccion", "afectaciones", "telefono"}


def completos(**cambios) -> dict:
    base = {
        "nombre": "Ana Prueba (FICTICIO)", "nombre_negocio": "Tienda Ficticia", "ciudad": "Cali",
        "barrio": "cali-granada", "direccion": "Calle Ficticia 1 # 1-01", "afectaciones": ["inventario_perdido"],
        "telefono": "3009990001", "necesidades": ["capital_trabajo"],
        "tipo_documento": "CC", "numero_documento": "9900000001",  # ficticio
    }
    return {**base, **cambios}


@pytest.fixture
def comerciante(ids):
    return Claims(uuid4(), UUID(ids.org_a), "comerciante")


def test_los_campos_traen_etiqueta_obligatoriedad_catalogos_y_aviso():
    r = registro.campos_del_registro()
    campos = r["campos"]
    assert {n for n, c in campos.items() if c["obligatorio"]} == OBLIGATORIOS
    assert campos["clave"]["obligatorio"] is False  # el canal crea la clave después, con el enlace
    assert [o["codigo"] for o in campos["ciudad"]["opciones"]] == ["Cali", "Pereira", "Manizales"]
    assert {"codigo": "cali-granada", "nombre": "Granada"} in campos["barrio"]["opciones_por_ciudad"]["Cali"]
    assert {"codigo": "inventario_perdido", "nombre": "Inventario perdido"} in campos["afectaciones"]["opciones"]
    assert campos["afectaciones"]["lista"] and campos["necesidades"]["lista"]
    assert {o["codigo"] for o in campos["tipo_documento"]["opciones"]} >= {"CC", "CE", "PPT"}
    assert r["aviso"]["version"] and r["aviso"]["texto"]


def test_validar_dice_lo_que_falta_sin_tocar_la_base():
    errores = registro.validar_registro({})
    assert set(errores) == OBLIGATORIOS
    assert registro.validar_registro(completos()) == {}
    assert "clave" in registro.validar_registro(completos(clave="111111", clave_confirmacion="111111"))
    assert "barrio" in registro.validar_registro(completos(barrio="pereira-centro"))
    assert "clave" in registro.validar_registro(completos(), exigir_clave=True)  # el formulario web la exige
    with pytest.raises(ValorInvalido, match="desconocidos"):
        registro.validar_registro(completos(saldo="1000"))


def test_confirmar_por_canal_crea_el_registro_y_repetir_no_duplica(comerciante):
    with datos.sesion(comerciante) as s:
        r = registro.confirmar_registro_de_canal(s, completos(), canal="whatsapp", clave_idempotencia="msg-1")
    assert r["estado"] == "creado" and r["beneficiario_id"] and r["negocio_id"]
    assert r["qr_emitido"] is True and "qr" not in {k for k in r if k != "qr_emitido"}
    assert not any("qr_codigo" in k for k in r)
    with datos.sesion(comerciante) as s:
        otra = registro.confirmar_registro_de_canal(s, completos(), canal="whatsapp", clave_idempotencia="msg-1")
        negocios = registro.listar_negocios(s, UUID(r["beneficiario_id"]))
    assert otra["estado"] == "duplicado_idempotente" and otra["negocio_id"] == r["negocio_id"]
    assert [n["id"] for n in negocios] == [r["negocio_id"]]


def test_un_registro_incompleto_no_guarda_nada(comerciante):
    with datos.sesion(comerciante) as s:
        r = registro.confirmar_registro_de_canal(s, completos(telefono=""), canal="chat", clave_idempotencia="m-2")
    assert r["estado"] == "invalido" and "telefono" in r["errores"]
    assert "beneficiario_id" not in r


@pytest.mark.parametrize("canal,clave", [("sms", "m-3"), ("chat", "  ")])
def test_canal_y_clave_de_idempotencia_son_obligatorios(comerciante, canal, clave):
    with datos.sesion(comerciante) as s, pytest.raises(ValorInvalido):
        registro.confirmar_registro_de_canal(s, completos(), canal=canal, clave_idempotencia=clave)
