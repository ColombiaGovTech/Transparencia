"""Portal de la entidad (issue #14): lo que la interfaz pide a la API y lo que puede recibir.

Corre con el backend JSON por HTTP, con la sesión simulada (cabeceras X-Traza-*), sobre las
mismas rutas que usan las páginas de `frontend/src/entidad/`. Las políticas de PostgreSQL las
prueban `test_postgres.py` y `test_rol_consulta.py`; aquí se fija lo que el portal promete.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.nucleo.claims import Claims

# Listados que abre el portal (una página por ruta; ver frontend/src/entidad/area.js).
LISTADOS = (
    "/api/identidad/organizaciones",
    "/api/ingesta/registros-ayuda",
    "/api/entregas/jornadas",
    "/api/entregas/entregas",
    "/api/entregas/programas",
)


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def cabeceras(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


def org_de(fila: dict, ruta: str) -> str:
    return fila["id"] if ruta.endswith("/organizaciones") else fila["organizacion_id"]


@pytest.fixture
def consulta_a(personas) -> Claims:
    return Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "consulta")


def test_el_inicio_trae_solo_la_organizacion_de_la_sesion(api, personas, ids, consulta_a):
    """CA-1: el nombre del inicio sale de aquí, y es el de la propia entidad para cada rol."""
    for claims, org in ((personas["entidad_a"], ids.org_a), (personas["entidad_b"], ids.org_b), (consulta_a, ids.org_a)):
        r = api.get("/api/identidad/organizaciones", headers=cabeceras(claims))
        assert r.status_code == 200
        assert [f["id"] for f in r.json()["datos"]] == [org]


@pytest.mark.parametrize("ruta", LISTADOS)
def test_cada_listado_del_portal_trae_solo_lo_de_la_entidad(api, personas, ids, ruta):
    """CA-2: importaciones, jornadas y entregas solo con registros de la organización de la sesión."""
    vistos = {}
    for nombre, org in (("entidad_a", ids.org_a), ("entidad_b", ids.org_b)):
        r = api.get(ruta, headers=cabeceras(personas[nombre]))
        assert r.status_code == 200, r.text
        filas = r.json()["datos"]
        assert all(org_de(f, ruta) == org for f in filas), f"{nombre} vio filas ajenas en {ruta}"
        vistos[nombre] = {f["id"] for f in filas}
    assert not vistos["entidad_a"] & vistos["entidad_b"]


def test_la_semilla_alcanza_para_que_la_prueba_anterior_signifique_algo(api, personas):
    """Sin datos de las dos entidades, CA-2 pasaría vacío."""
    for ruta in ("/api/entregas/jornadas", "/api/entregas/entregas"):
        for nombre in ("entidad_a", "entidad_b"):
            assert api.get(ruta, headers=cabeceras(personas[nombre])).json()["total"] > 0, (ruta, nombre)


@pytest.mark.parametrize("recurso", ("jornadas", "entregas", "programas"))
def test_un_registro_ajeno_responde_igual_que_uno_que_no_existe(api, personas, recurso):
    """CA-3: pedir por identificador un registro de B desde A es indistinguible de uno inexistente."""
    ajeno = api.get(f"/api/entregas/{recurso}", headers=cabeceras(personas["entidad_b"])).json()["datos"][0]["id"]
    a = cabeceras(personas["entidad_a"])
    r_ajeno = api.get(f"/api/entregas/{recurso}/{ajeno}", headers=a)
    r_inexistente = api.get(f"/api/entregas/{recurso}/{uuid.uuid4()}", headers=a)
    assert r_ajeno.status_code == r_inexistente.status_code == 404
    assert r_ajeno.json() == r_inexistente.json()
    assert ajeno not in r_ajeno.text


def test_una_organizacion_ajena_tampoco_se_distingue(api, personas, ids):
    a = cabeceras(personas["entidad_a"])
    r_ajena = api.get(f"/api/identidad/organizaciones/{ids.org_b}", headers=a)
    r_inexistente = api.get(f"/api/identidad/organizaciones/{uuid.uuid4()}", headers=a)
    assert r_ajena.status_code == r_inexistente.status_code == 404
    assert r_ajena.json() == r_inexistente.json()


def test_sin_sesion_el_portal_no_recibe_nada(api):
    for ruta in LISTADOS:
        assert api.get(ruta).status_code == 401, ruta


@pytest.mark.parametrize("rol", ("comerciante", "entregador"))
def test_comerciante_y_entregador_no_ven_las_coincidencias_de_la_entidad(api, personas, rol):
    """CA-5 en la API: el área de coincidencias es de quien opera en la entidad."""
    claims = personas["comerciante_a" if rol == "comerciante" else "entregador_a"]
    r = api.get("/api/conciliacion/senales-registro-ciudadano", headers=cabeceras(claims))
    assert r.status_code in (401, 403)


def test_peticiones_simultaneas_de_dos_entidades_no_se_cruzan(api, personas, ids):
    """CL-6: el contexto se fija por petición; con peticiones intercaladas cada una ve solo lo suyo."""
    trabajos = [("entidad_a", ids.org_a), ("entidad_b", ids.org_b)] * 20

    def pedir(trabajo):
        nombre, org = trabajo
        filas = api.get("/api/entregas/entregas", headers=cabeceras(personas[nombre])).json()["datos"]
        return all(f["organizacion_id"] == org for f in filas) and len(filas) > 0

    with ThreadPoolExecutor(max_workers=8) as grupo:
        assert all(grupo.map(pedir, trabajos))


@pytest.mark.parametrize("ruta", LISTADOS)
def test_consulta_lee_solo_lo_de_su_entidad(api, ids, consulta_a, ruta):
    """El veedor (rol consulta, #47) lee las pantallas del portal, y solo con lo de su organización."""
    r = api.get(ruta, headers=cabeceras(consulta_a))
    assert r.status_code == 200, r.text
    assert all(org_de(f, ruta) == ids.org_a for f in r.json()["datos"])
