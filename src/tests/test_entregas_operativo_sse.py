"""Posiciones de entregadores y eventos SSE del mapa operativo (issue #21, ADR 0010)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.nucleo.claims import Claims

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")


def cab(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def test_entregador_reporta_posicion_en_jornada_y_solo_su_entidad_la_ve(api, personas):
    r_sin = api.post("/api/entregas/posicion", json={"lat": 3.4516, "lon": -76.532})
    assert r_sin.status_code == 401
    assert api.post("/api/entregas/posicion", headers=cab(personas["entidad_a"]), json={"lat": 3.45, "lon": -76.53}).status_code == 403

    r_ok = api.post("/api/entregas/posicion", headers=cab(personas["entregador_a"]), json={"lat": 3.4516, "lon": -76.532})
    assert r_ok.status_code == 200 and r_ok.json()["lat"] == 3.4516

    pos_a = api.get("/api/entregas/posiciones", headers=cab(personas["entidad_a"]))
    assert pos_a.status_code == 200 and pos_a.headers["cache-control"] == "no-store"
    assert pos_a.json()["total"] == 1

    # Otra entidad no ve posiciones ajenas (regla 5).
    pos_b = api.get("/api/entregas/posiciones", headers=cab(personas["entidad_b"]))
    assert pos_b.status_code == 200 and pos_b.json()["total"] == 0


def test_flujo_sse_exige_entidad_y_responde_event_stream_sin_cache(api, personas):
    assert api.get("/api/entregas/eventos?una_vez=true").status_code == 401
    assert api.get("/api/entregas/eventos?una_vez=true", headers=cab(personas["comerciante_a"])).status_code == 403
    r = api.get("/api/entregas/eventos?una_vez=true", headers=cab(personas["entidad_a"]))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-store"
    assert "event: actualizado" in r.text
