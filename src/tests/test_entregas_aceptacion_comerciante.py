"""Aceptación de confirmación de entrega desde el celular del comerciante (issue #25).

Cubre CA-1 a CA-9 y CL-1 a CL-6 sobre el contrato, las rutas JSON y las vistas HTML sin JavaScript.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.auditoria import contrato as auditoria
from app.modulos.entregas import contrato as entregas
from app.nucleo import datos, simulacion
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import ErrorDeDatos, Prohibido

from .ayuda_qr import qr_real

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")


def cab(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def _llevar_a_en_camino(personas, ids) -> tuple[UUID, str]:
    entrega = UUID(ids.entregas[ids.juan])
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.cambiar_estado(s, entrega, "en_camino")
    return entrega, qr_real(personas, ids.juan)


def test_ca1_ca2_ca8_ca9_escaneo_deja_aceptacion_pendiente_en_en_camino_y_comerciante_acepta_sin_js(api, personas, ids):
    entrega, qr = _llevar_a_en_camino(personas, ids)
    with datos.sesion(personas["entregador_a"]) as s:
        vista = entregas.escanear_qr(s, entrega, qr)
    assert vista["negocio"]

    juan = cab(personas["comerciante_a"])
    pendientes = api.get("/api/entregas/mis-apoyos/pendientes", headers=juan)
    assert pendientes.status_code == 200 and pendientes.headers["cache-control"] == "no-store"
    assert [p["id"] for p in pendientes.json()["datos"]] == [str(entrega)]
    assert pendientes.json()["datos"][0]["estado"] == "en_camino"

    # Vista HTML sin JS (CA-1, CA-8, CA-9).
    pagina = api.get("/api/entregas/web/mis-apoyos", headers=juan)
    assert pagina.status_code == 200 and pagina.headers["cache-control"] == "no-store"
    assert "<script" not in pagina.text.lower() and len(pagina.content) <= 100 * 1024
    assert "Aceptar recepción de entrega" in pagina.text

    # Acepta desde la sesión del comerciante (CA-2, CA-6).
    r = api.post(
        f"/api/entregas/mis-apoyos/{entrega}/aceptacion",
        headers={**juan, "Idempotency-Key": "idem-aceptar-1"},
    )
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json()["estado"] == "confirmada"

    # Repetición idempotente no agrega segundo evento (CA-6, CL-3).
    r2 = api.post(
        f"/api/entregas/mis-apoyos/{entrega}/aceptacion",
        headers={**juan, "Idempotency-Key": "idem-aceptar-1"},
    )
    assert r2.status_code == 200 and r2.json() == r.json()

    with datos.sesion(personas["entidad_a"]) as s:
        hist = entregas.historial_de_entrega(s, entrega)
    confirmaciones = [e for e in hist if e["estado_nuevo"] == "confirmada"]
    assert len(confirmaciones) == 1
    assert confirmaciones[0]["sesion_aceptacion"] == "beneficiario"

    with datos.sesion(personas["admin_a"]) as s:
        aud = auditoria.consultar(s)
    assert any(
        f["accion"] == "entrega.confirmar" and f["detalle"].get("sesion_aceptacion") == "beneficiario"
        for f in aud
    )


def test_ca3_sin_escaneo_pendiente_se_rechaza_y_no_confirma(api, personas, ids):
    entrega, _ = _llevar_a_en_camino(personas, ids)
    juan = cab(personas["comerciante_a"])
    r = api.post(f"/api/entregas/mis-apoyos/{entrega}/aceptacion", headers=juan)
    assert r.status_code == 409
    pagina = api.get("/api/entregas/web/mis-apoyos", headers=juan)
    assert "Aceptar recepción de entrega" not in pagina.text


def test_ca4_cl2_conviven_entregador_y_comerciante_y_segundo_intento_falla(api, personas, ids):
    entrega, qr = _llevar_a_en_camino(personas, ids)
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.escanear_qr(s, entrega, qr)
        entregas.confirmar_con_qr(s, entrega, qr)

    juan = cab(personas["comerciante_a"])
    assert api.get("/api/entregas/mis-apoyos/pendientes", headers=juan).json()["datos"] == []
    assert api.post(f"/api/entregas/mis-apoyos/{entrega}/aceptacion", headers=juan).status_code == 409


def test_ca5_ca7_aislamiento_entre_comerciantes_y_otros_roles(api, personas, ids):
    entrega, qr = _llevar_a_en_camino(personas, ids)
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.escanear_qr(s, entrega, qr)

    otro = Claims(uuid4(), UUID(ids.org_a), "comerciante")
    assert api.get("/api/entregas/mis-apoyos/pendientes", headers=cab(otro)).json()["datos"] == []
    assert api.post(f"/api/entregas/mis-apoyos/{entrega}/aceptacion", headers=cab(otro)).status_code == 403
    assert api.post(f"/api/entregas/mis-apoyos/{entrega}/aceptacion").status_code == 401
    for rol in ("entidad_a", "entregador_a", "admin_a"):
        assert api.post(f"/api/entregas/mis-apoyos/{entrega}/aceptacion", headers=cab(personas[rol])).status_code == 403


def test_cl1_aceptacion_vencida_deja_de_ofrecerse(api, personas, ids):
    entrega, qr = _llevar_a_en_camino(personas, ids)
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.escanear_qr(s, entrega, qr)
    with simulacion.lock:
        simulacion.aceptaciones_pendientes[str(entrega)]["vence_en"] = (
            datetime.now(timezone.utc) - timedelta(minutes=1)
        ).isoformat()

    juan = cab(personas["comerciante_a"])
    assert api.get("/api/entregas/mis-apoyos/pendientes", headers=juan).json()["datos"] == []
    assert api.post(f"/api/entregas/mis-apoyos/{entrega}/aceptacion", headers=juan).status_code == 409


def test_cl4_entrega_observada_rechaza_aceptacion_con_texto_fijado(api, personas, ids):
    entrega, qr = _llevar_a_en_camino(personas, ids)
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.escanear_qr(s, entrega, qr)
        entregas.confirmar_sin_qr(s, entrega, motivo="qr_ilegible", nota="Pantalla rota FICTICIO")
    with datos.sesion(personas["entidad_a"]) as s:  # la entidad revisa el reporte sin QR y lo deja observado
        entregas.cambiar_estado(s, entrega, "observada")
    juan = cab(personas["comerciante_a"])
    r = api.post(f"/api/entregas/mis-apoyos/{entrega}/aceptacion", headers=juan)
    assert r.status_code == 409 and entregas.TEXTO_EN_REVISION in r.text


def test_cl5_registro_anulado_pierde_acceso(personas, ids):
    entrega, qr = _llevar_a_en_camino(personas, ids)
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.escanear_qr(s, entrega, qr)
    with datos.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("beneficiario", ids.juan, "anulación de prueba (FICTICIO)")
    with datos.sesion(personas["comerciante_a"]) as s:
        assert entregas.aceptaciones_pendientes(s) == []
        with pytest.raises(Prohibido):
            entregas.aceptar_confirmacion_como_beneficiario(s, entrega)


def test_cl6_fallo_de_persistencia_responde_503_con_texto_fijado(api, personas, ids, monkeypatch):
    entrega, qr = _llevar_a_en_camino(personas, ids)
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.escanear_qr(s, entrega, qr)

    def fallo(*_a, **_kw):
        raise ErrorDeDatos("fallo simulado")

    monkeypatch.setattr(entregas, "aceptar_confirmacion_como_beneficiario", fallo)
    r = api.post(f"/api/entregas/mis-apoyos/{entrega}/aceptacion", headers=cab(personas["comerciante_a"]))
    assert r.status_code == 503 and entregas.TEXTO_ERROR_GUARDADO_RESPUESTA in r.text
