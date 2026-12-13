"""Las rutas de las concesiones de lectura entre entidades (issue #12, CA-26 y la parte de CA-27 sobre quién concede).

Con sesión simulada (cabeceras) sobre el backend JSON, como `test_simulacion_rutas.py`. Que el
contrato se comporta igual en JSON y en PostgreSQL ya lo prueban `test_concesiones.py`.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.nucleo.claims import Claims

RUTA = "/api/identidad/concesiones"
SENSIBLES = ("seudonimo_documento", "contacto_cifrado", "version_llave")


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def cab(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


def de(org: str, rol: str) -> Claims:
    return Claims(uuid.uuid4(), uuid.UUID(org), rol)


@pytest.fixture
def admin_a(personas) -> Claims:
    return personas["admin_a"]


@pytest.fixture
def admin_b(ids) -> Claims:
    return de(ids.org_b, "admin")


def conceder(api, claims: Claims, receptora: str, **extra):
    return api.post(RUTA, headers=cab(claims), json={"organizacion_receptora_id": receptora, **extra})


def lee_a(api, claims: Claims, ids) -> int:
    """Estado HTTP al pedir un beneficiario del padrón de A."""
    return api.get(f"/api/identidad/beneficiarios/{ids.juan}", headers=cab(claims)).status_code


def test_el_admin_escoge_la_receptora_de_una_lista_con_id_nombre_y_tipo(api, ids, personas, admin_a, admin_b):
    r = api.get("/api/identidad/receptoras-de-concesion", headers=cab(admin_a))
    assert r.status_code == 200
    receptoras = r.json()["datos"]
    assert all(set(f) == {"id", "nombre", "tipo"} for f in receptoras)
    ids_a = {f["id"] for f in receptoras}
    assert ids.org_b in ids_a and r.json()["total"] == len(receptoras)
    assert ids.org_a not in ids_a and ids.org_ciudadana not in ids_a, "ni la propia organización ni el registro ciudadano"
    de_b = {f["id"] for f in api.get("/api/identidad/receptoras-de-concesion", headers=cab(admin_b)).json()["datos"]}
    assert ids.org_a in de_b and ids.org_b not in de_b and ids.org_ciudadana not in de_b
    for quien in (personas["entidad_a"], de(ids.org_a, "consulta"), personas["entregador_a"], personas["comerciante_a"]):
        assert api.get("/api/identidad/receptoras-de-concesion", headers=cab(quien)).json() == {"datos": [], "total": 0}, quien.rol


def test_conceder_leer_anular_y_ver_que_deja_de_leer(api, ids, personas, admin_a, admin_b):
    assert lee_a(api, personas["entidad_b"], ids) == 404
    r = conceder(api, admin_a, ids.org_b)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["organizacion_id"] == ids.org_a and c["organizacion_receptora_id"] == ids.org_b
    assert c["creado_por"] == str(admin_a.usuario_id) and c["anulado_en"] is None and c["vence_en"] > c["creado_en"]
    # La receptora lee el padrón de A, sin las columnas sensibles; la ven los dos administradores y nadie más.
    assert lee_a(api, personas["entidad_b"], ids) == 200
    assert not set(SENSIBLES) & set(api.get(f"/api/identidad/beneficiarios/{ids.juan}", headers=cab(personas["entidad_b"])).json())
    for claims in (admin_a, admin_b):
        assert api.get(RUTA, headers=cab(claims)).json()["total"] == 1
    for claims in (personas["entidad_a"], personas["entidad_b"], de(ids.org_b, "consulta")):
        assert api.get(RUTA, headers=cab(claims)).json()["total"] == 0, claims.rol
    # La receptora no la anula; quien no la ve ni sabe que existe; la dueña sí.
    anulacion = f"{RUTA}/{c['id']}/anulacion"
    assert api.post(anulacion, headers=cab(admin_b), json={"motivo": "no me corresponde"}).status_code == 403
    assert api.post(anulacion, headers=cab(personas["entidad_a"]), json={"motivo": "un operador no anula"}).status_code == 404
    assert lee_a(api, personas["entidad_b"], ids) == 200
    anulada = api.post(anulacion, headers=cab(admin_a), json={"motivo": "se terminó el convenio de apoyo"})
    assert anulada.status_code == 200, anulada.text
    assert anulada.json()["anulado_por"] == str(admin_a.usuario_id) and anulada.json()["anulado_motivo"]
    assert lee_a(api, personas["entidad_b"], ids) == 404
    assert api.post(anulacion, headers=cab(admin_a), json={"motivo": "otra vez"}).status_code == 409
    assert api.get(f"{RUTA}?incluir_anuladas=true", headers=cab(admin_a)).json()["total"] == 1
    assert api.get(RUTA, headers=cab(admin_a)).json()["total"] == 0, "la anulada deja la lista, no la tabla"


def test_la_vigencia_por_defecto_es_de_30_dias_y_el_admin_puede_escoger_otra(api, ids, admin_a):
    from datetime import datetime

    def dias(c: dict) -> float:
        return (datetime.fromisoformat(c["vence_en"]) - datetime.fromisoformat(c["creado_en"])).total_seconds() / 86400

    r = conceder(api, admin_a, ids.org_b)
    assert round(dias(r.json())) == 30
    api.post(f"{RUTA}/{r.json()['id']}/anulacion", headers=cab(admin_a), json={"motivo": "cambio de plazo"})
    assert round(dias(conceder(api, admin_a, ids.org_b, dias=7).json())) == 7


@pytest.mark.parametrize("quien", ["entidad_a", "entregador_a", "comerciante_a"])
def test_solo_el_admin_concede(api, ids, personas, quien):
    assert conceder(api, personas[quien], ids.org_b).status_code == 403
    assert conceder(api, de(ids.org_a, "consulta"), ids.org_b).status_code == 403
    assert lee_a(api, personas["entidad_b"], ids) == 404


def test_el_admin_de_b_no_concede_el_padron_de_a(api, ids, admin_b, personas):
    """La concesión siempre es de la organización de quien la da: pedir la de otra no existe en la API."""
    r = conceder(api, admin_b, ids.org_a)
    assert r.status_code == 201 and r.json()["organizacion_id"] == ids.org_b
    assert lee_a(api, personas["entidad_a"], ids) == 200, "A lee lo suyo"
    assert api.get(f"/api/identidad/beneficiarios/{ids.pedro}", headers=cab(personas["entidad_a"])).status_code == 200


@pytest.mark.parametrize("armar,codigo", [
    (lambda ids: {"organizacion_receptora_id": ids.org_b, "dias": 0}, 422),
    (lambda ids: {"organizacion_receptora_id": ids.org_b, "dias": 366}, 422),
    (lambda ids: {"organizacion_receptora_id": ids.org_b, "dias": "treinta"}, 422),
    (lambda ids: {"organizacion_receptora_id": "no-es-un-uuid"}, 422),
    (lambda ids: {}, 422),
    (lambda ids: {"organizacion_receptora_id": ids.org_a}, 422),  # la propia
    (lambda ids: {"organizacion_receptora_id": str(uuid.uuid4())}, 409),  # no existe
], ids=["0 dias", "366 dias", "dias en letras", "no es uuid", "sin receptora", "la propia", "no existe"])
def test_lo_que_no_es_una_concesion_valida_se_rechaza_y_no_deja_nada(api, ids, admin_a, armar, codigo):
    r = api.post(RUTA, headers=cab(admin_a), json=armar(ids))
    assert r.status_code == codigo, r.text
    assert api.get(f"{RUTA}?incluir_anuladas=true", headers=cab(admin_a)).json()["total"] == 0


def test_dos_concesiones_vigentes_a_la_misma_entidad_chocan(api, ids, admin_a):
    assert conceder(api, admin_a, ids.org_b).status_code == 201
    assert conceder(api, admin_a, ids.org_b).status_code == 409


def test_sin_sesion_no_hay_acceso(api, ids):
    assert api.post(RUTA, json={"organizacion_receptora_id": ids.org_b}).status_code in (401, 403)
    assert api.get(RUTA).status_code in (401, 403)
    assert api.get("/api/identidad/receptoras-de-concesion").status_code in (401, 403)
