"""Las rutas de la oferta que publica la entidad (ADR 0024, T8 y T13).

Con sesión simulada (cabeceras) sobre el backend JSON, como `test_concesiones_http.py`. Que el
contrato se comporta igual en JSON y en PostgreSQL ya lo prueba `test_oferta.py`.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.nucleo.claims import Claims

from .test_oferta import OFERTA_NUEVA


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def cab(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


def test_la_entidad_publica_por_la_api_y_el_publico_ve_el_contacto_sin_la_organizacion(api, personas):
    r = api.post("/api/oferta/propias", headers=cab(personas["entidad_a"]), json={**OFERTA_NUEVA, "publicar": True})
    assert r.status_code == 201, r.text
    codigo = r.json()["codigo"]
    publica = api.get(f"/api/oferta/ofertas/{codigo}")
    assert publica.status_code == 200
    assert publica.json()["contacto_valor"] == "reactivacion@cali.gov.co" and "organizacion_id" not in publica.json()
    catalogo = api.get("/api/oferta/ofertas").json()
    assert codigo in {o["codigo"] for o in catalogo["datos"]}
    assert "Alcaldía Ficticia de Cali (FICTICIO)" in catalogo["entidades"].values()
    propias = api.get("/api/oferta/propias", headers=cab(personas["entidad_a"])).json()["datos"]
    assert codigo in {o["codigo"] for o in propias}


def test_el_borrador_se_publica_se_cierra_y_se_anula_por_la_api(api, personas):
    h = cab(personas["entidad_a"])
    codigo = api.post("/api/oferta/propias", headers=h, json=OFERTA_NUEVA).json()["codigo"]
    assert api.get(f"/api/oferta/ofertas/{codigo}").status_code == 404  # borrador: no es público
    assert api.post(f"/api/oferta/propias/{codigo}/publicar", headers=h).json()["estado"] == "publicada"
    assert api.post(f"/api/oferta/propias/{codigo}/cerrar", headers=h).json()["estado"] == "cerrada"
    assert api.post(f"/api/oferta/propias/{codigo}/publicar", headers=h).status_code == 409  # no retrocede
    anulada = api.post(f"/api/oferta/propias/{codigo}/anular", headers=h, json={"motivo": "Se corrige el monto"})
    assert anulada.status_code == 200 and anulada.json()["anulado_en"]


def test_el_veedor_y_la_ciudadania_no_publican(api, personas):
    veedor = Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "consulta")
    assert api.post("/api/oferta/propias", headers=cab(veedor), json=OFERTA_NUEVA).status_code == 403
    assert api.post("/api/oferta/propias", json=OFERTA_NUEVA).status_code == 401
    assert api.get("/api/oferta/propias").status_code == 401
    assert api.get("/api/oferta/propias", headers=cab(veedor)).status_code == 200  # lee lo de su organización
    comerciante = api.get("/api/oferta/propias", headers=cab(personas["comerciante_a"]))
    assert comerciante.status_code == 200 and comerciante.json()["datos"] == []  # no es de una entidad: nada que ver


def test_un_contacto_personal_se_rechaza_con_422(api, personas):
    r = api.post("/api/oferta/propias", headers=cab(personas["entidad_a"]),
                 json={**OFERTA_NUEVA, "contacto_canal": "telefono", "contacto_valor": "300 123 4567"})
    assert r.status_code == 422 and "celular" in r.text


def test_las_opciones_del_formulario_llegan_con_la_oferta_propia(api, personas):
    r = api.get("/api/oferta/propias", headers=cab(personas["entidad_a"]))
    assert r.status_code == 200
    assert {"focos", "alcances", "sectores", "canales_acceso", "canales_contacto", "formalidades"} <= set(r.json()["opciones"])
