"""Seguir mi apoyo sin cuenta (#108): número de solicitud y consulta con teléfono."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.identidad import contrato as identidad
from app.modulos.registro import rutas, seguridad
from app.nucleo import datos

TELEFONO = "3123456789"


def _crear(personas, *, documento: str = "2000000099", telefono: str = TELEFONO):
    with datos.sesion(personas["entidad_a"]) as s:
        return identidad.crear_beneficiario(
            s,
            tipo_documento="CC",
            numero_documento=documento,
            contacto={"nombre": "Persona de prueba (FICTICIO)", "telefono": telefono},
        )


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def test_el_numero_es_legible_aleatorio_y_unico(personas):
    uno = _crear(personas, documento="2000000097", telefono="3123456701")
    otro = _crear(personas, documento="2000000098", telefono="3123456702")
    for fila in (uno, otro):
        assert re.fullmatch(r"SOL[A-Z2-9]{10}", fila["numero_solicitud"])
    assert uno["numero_solicitud"] != otro["numero_solicitud"]
    assert not uno["numero_solicitud"][3:].isdigit(), "no puede ser una secuencia numérica"


def test_con_numero_y_telefono_correctos_devuelve_solo_su_estado(api, personas):
    fila = _crear(personas)
    r = api.post(
        "/api/registro/seguimiento",
        json={"numero_solicitud": fila["numero_solicitud"], "telefono": TELEFONO},
    )
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["numero_solicitud"].startswith("SOL-")
    assert isinstance(cuerpo["apoyos"], list)
    assert "beneficiario_id" not in cuerpo and "telefono" not in cuerpo
    for apoyo in cuerpo["apoyos"]:
        assert set(apoyo) == {"estado", "entidad", "apoyo", "fecha"}


def test_solo_devuelve_las_entregas_de_esa_persona(api, personas):
    una = _crear(personas, documento="2000000094", telefono="3123456711")
    otra = _crear(personas, documento="2000000095", telefono="3123456712")
    with datos.sesion(personas["entidad_a"]) as s:
        jornada = s.repo("entregas").listar("jornada")[0]
        s.repo("entregas").insertar(
            "entrega",
            {"jornada_id": jornada["id"], "beneficiario_id": una["id"], "estado": "programada"},
        )
    r_una = api.post(
        "/api/registro/seguimiento",
        json={"numero_solicitud": una["numero_solicitud"], "telefono": "3123456711"},
    )
    r_otra = api.post(
        "/api/registro/seguimiento",
        json={"numero_solicitud": otra["numero_solicitud"], "telefono": "3123456712"},
    )
    assert len(r_una.json()["apoyos"]) == 1
    assert r_otra.json()["apoyos"] == []


def test_numero_inexistente_y_telefono_equivocado_dan_la_misma_respuesta(api, personas):
    fila = _crear(personas)
    inexistente = api.post(
        "/api/registro/seguimiento",
        json={"numero_solicitud": "SOLZZZZZZZZZZ", "telefono": TELEFONO},
    )
    equivocado = api.post(
        "/api/registro/seguimiento",
        json={"numero_solicitud": fila["numero_solicitud"], "telefono": "3000000000"},
    )
    assert inexistente.status_code == equivocado.status_code == 404
    assert inexistente.json() == equivocado.json()


def test_el_limite_por_ip_corta_los_intentos(api, personas, monkeypatch):
    monkeypatch.setattr(rutas, "_SEGUIMIENTO_POR_IP", seguridad.LimitadorFrecuencia(limite=2, ventana_segundos=900))
    fila = _crear(personas)
    for _ in range(2):
        assert api.post(
            "/api/registro/seguimiento",
            json={"numero_solicitud": fila["numero_solicitud"], "telefono": TELEFONO},
        ).status_code == 200
    r = api.post(
        "/api/registro/seguimiento",
        json={"numero_solicitud": fila["numero_solicitud"], "telefono": TELEFONO},
    )
    assert r.status_code == 429 and r.headers["retry-after"]


def test_la_pagina_sin_javascript_muestra_el_formulario_y_consulta(api, personas):
    assert api.get("/api/registro/web/seguimiento").status_code == 200
    fila = _crear(personas, documento="2000000096", telefono="3123456703")
    r = api.post(
        "/api/registro/web/seguimiento",
        data={"numero_solicitud": fila["numero_solicitud"], "telefono": "3123456703"},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert r.status_code == 200
    assert "Solicitud" in r.text and fila["numero_solicitud"] not in r.text
    assert "OL-" in r.text  # el número se muestra formateado, con guiones
