"""Casos de punta a punta que el guion de Juan no recorre, por la API y con la semilla FICTICIA.

Cubren criterios de terminado del MVP (docs/producto/mvp-traza.md) y del flujo C:
- una entrega solo reportada nunca suma como confirmada en el corte público;
- un entregador no confirma una entrega asignada a otro;
- la misma confirmación repetida por la red produce un solo evento.

Mientras las rutas de entregas (#19, #25) y del observatorio (#20) sean las simulaciones del
#50, estos casos verifican la simulación; cuando lleguen las reales deben seguir pasando.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.nucleo.claims import Claims

from .test_guion_demo import cabeceras


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


@pytest.fixture
def entregadores(semilla) -> dict[str, tuple[str, Claims]]:
    """Entregadores de la Alcaldía ficticia: nombre -> (entregador_id, claims)."""
    nombres = {f["usuario_id"]: f["nombre_visible"].split()[1] for f in semilla["usuario_organizacion"]
               if f["rol"] == "entregador"}
    return {
        nombres[e["usuario_id"]]: (e["id"], Claims(UUID(e["usuario_id"]), UUID(e["organizacion_id"]), "entregador"))
        for e in semilla["entregador"] if e["usuario_id"] in nombres
    }


def entregas_asignadas_a(semilla, entregador_id: str) -> list[dict[str, Any]]:
    return [e for e in semilla["entrega"]
            if e["entregador_id"] == entregador_id and e["estado"] == "asignada" and e["anulado_en"] is None]


def eventos_de(api: TestClient, admin: Claims, entidad_id: str) -> int:
    filas = api.get("/api/auditoria/eventos", headers=cabeceras(admin)).json()["datos"]
    # El intento rechazado queda en la auditoría por el CL-6 del #19, pero no es un evento de la entrega.
    return sum(1 for f in filas if f["entidad_id"] == entidad_id and f["accion"] != "entrega.escaneo_rechazado")


def qr_de(api: TestClient, entidad: Claims, beneficiario_id: str) -> str:
    respuesta = api.get(f"/api/identidad/beneficiarios/{beneficiario_id}/qr", headers=cabeceras(entidad))
    assert respuesta.status_code == 200, respuesta.text
    return respuesta.json()["codigo"]


def confirmar(api: TestClient, claims: Claims, entrega_id: str, codigo: str, clave: str):
    return api.post(f"/api/entregas/entregas/{entrega_id}/confirmacion", headers={**cabeceras(claims), "Idempotency-Key": clave},
                    json={"codigo_qr": codigo, "aceptacion_beneficiario": True})


def estado(api: TestClient, claims: Claims, entrega_id: str, nuevo: str) -> None:
    respuesta = api.post(f"/api/entregas/entregas/{entrega_id}/estado", headers=cabeceras(claims), json={"estado": nuevo})
    assert respuesta.status_code == 200, respuesta.text


def leer_estado(api: TestClient, entidad: Claims, entrega_id: str) -> str:
    return api.get(f"/api/entregas/entregas/{entrega_id}", headers=cabeceras(entidad)).json()["estado"]


def test_un_entregador_no_confirma_una_entrega_ajena(api, semilla, personas, entregadores):
    entidad = personas["entidad_a"]
    uno_id, uno = entregadores["Uno"]
    dos_id, _ = entregadores["Dos"]
    ajena = entregas_asignadas_a(semilla, dos_id)[0]
    assert ajena["entregador_id"] != uno_id

    respuesta = confirmar(api, uno, ajena["id"], qr_de(api, entidad, ajena["beneficiario_id"]), "caso-ajena")

    assert respuesta.status_code in (403, 404), f"{respuesta.status_code}: {respuesta.text[:200]}"
    assert leer_estado(api, entidad, ajena["id"]) == "asignada"
    assert ajena["id"] not in {e["id"] for e in api.get("/api/entregas/entregas", headers=cabeceras(uno)).json()["datos"]}


def test_la_misma_confirmacion_repetida_produce_un_solo_evento(api, semilla, personas, entregadores):
    entidad, admin = personas["entidad_a"], personas["admin_a"]
    dos_id, dos = entregadores["Dos"]
    entrega = entregas_asignadas_a(semilla, dos_id)[0]
    codigo = qr_de(api, entidad, entrega["beneficiario_id"])
    estado(api, dos, entrega["id"], "en_camino")

    primera = confirmar(api, dos, entrega["id"], codigo, "caso-red-lenta")
    assert primera.status_code == 200, primera.text
    eventos_tras_la_primera = eventos_de(api, admin, entrega["id"])

    repetida = confirmar(api, dos, entrega["id"], codigo, "caso-red-lenta")
    assert repetida.status_code == 200, "la misma petición repetida devuelve el resultado de la primera"
    assert repetida.json()["estado"] == primera.json()["estado"] == "confirmada"
    assert eventos_de(api, admin, entrega["id"]) == eventos_tras_la_primera, "repetir no agrega eventos"

    otro_intento = confirmar(api, dos, entrega["id"], codigo, "caso-segundo-intento")
    assert otro_intento.status_code == 409, "un segundo intento con otra clave se rechaza"
    assert eventos_de(api, admin, entrega["id"]) == eventos_tras_la_primera


def test_una_entrega_reportada_no_suma_como_confirmada(api, semilla, personas, entregadores):
    entidad = personas["entidad_a"]
    dos_id, dos = entregadores["Dos"]
    entrega = entregas_asignadas_a(semilla, dos_id)[-1]
    zona = api.get(f"/api/entregas/jornadas/{entrega['jornada_id']}", headers=cabeceras(entidad)).json()["zona_codigo"]

    def confirmadas_publicas() -> Any:
        assert api.post("/api/observatorio/cortes", headers=cabeceras(entidad)).status_code == 201
        filas = api.get("/api/observatorio/cifras").json()["datos"]
        return next(f["entregas_confirmadas"] for f in filas if f["zona_codigo"] == zona)

    antes = confirmadas_publicas()
    assert isinstance(antes, int), "la zona necesita 5 o más personas para que la cifra se vea y el caso pruebe algo"
    estado(api, dos, entrega["id"], "en_camino")
    estado(api, dos, entrega["id"], "reportada")
    assert leer_estado(api, entidad, entrega["id"]) == "reportada"

    assert confirmadas_publicas() == antes, "reportada no es confirmada: la cifra pública no cambia"
