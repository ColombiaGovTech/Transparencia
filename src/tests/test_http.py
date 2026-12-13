"""La API de punta a punta con el backend JSON: arranca sin base y sirve los datos simulados."""

from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import crear_app
from app.nucleo import configuracion, db
from app.nucleo.configuracion import ConfigInvalida
from app.nucleo.modulos import MODULOS

from .conftest import config_de_prueba

SENSIBLES = ("seudonimo_documento", "contacto_cifrado", "version_llave")


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def cabeceras(claims) -> dict[str, str]:
    return {
        "X-Traza-Usuario": str(claims.usuario_id),
        "X-Traza-Organizacion": str(claims.organizacion_id),
        "X-Traza-Rol": claims.rol,
    }


def rutas_de_lectura(app: FastAPI) -> list[str]:
    """Listados de los módulos (GET sin parámetros de ruta), según el esquema OpenAPI."""
    return sorted(
        ruta for ruta, metodos in app.openapi()["paths"].items()
        if ruta.count("/") == 3 and "{" not in ruta and "get" in metodos and ruta not in (
            "/api/health",
            "/api/hello",
            "/api/identidad/sesion",
            "/api/conciliacion/senales-registro-ciudadano",
            "/api/conciliacion/umbrales",
            "/api/entregas/eventos",
        )
    )


def test_health_informa_el_backend_de_datos(api):
    respuesta = api.get("/api/health")
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["status"] == "ok"
    assert cuerpo["datos"] == {"backend": "json"}
    assert respuesta.headers["cache-control"] == "no-store"


def test_hello_se_conserva(api):
    cuerpo = api.get("/api/hello").json()
    assert cuerpo["message"] == "hola" and cuerpo["environment"] == "test"


def test_arranca_sin_base_de_datos_aunque_el_backend_sea_postgres(escribir_config):
    escribir_config(datos__backend="postgres")  # la URL de la prueba apunta a un puerto sin servidor
    with TestClient(crear_app()) as cliente:
        assert cliente.get("/api/health").json()["datos"] == {"backend": "postgres"}
    assert db._pool is None, "el pool no se crea hasta que alguien pide datos"


def test_si_falta_una_clave_la_api_no_arranca_y_nombra_solo_claves(escribir_config):
    cfg = config_de_prueba()
    secreto = cfg["seguridad"]["seudonimo"]["llaves"]["1"]
    del cfg["seguridad"]["cifrado"]
    escribir_config(cfg)
    with pytest.raises(ConfigInvalida) as err:
        with TestClient(crear_app()):
            pass
    assert "seguridad.cifrado" in str(err.value)
    assert secreto not in str(err.value)


def test_los_routers_se_montan_bajo_api_y_el_nombre_del_modulo(monkeypatch):
    montados = []
    original = FastAPI.include_router

    def espia(self, router, *, prefix="", **kwargs):
        montados.append(prefix)
        return original(self, router, prefix=prefix, **kwargs)

    monkeypatch.setattr(FastAPI, "include_router", espia)
    crear_app()
    assert montados == [f"/api/{m}" for m in MODULOS]


def test_cada_modulo_con_tablas_expone_su_lectura(api):
    rutas = rutas_de_lectura(api.app)
    assert {"/api/identidad/beneficiarios", "/api/registro/negocios", "/api/ingesta/registros-ayuda",
            "/api/entregas/entregas", "/api/observatorio/zonas", "/api/auditoria/eventos"} <= set(rutas)


RUTAS_PUBLICAS = {"/api/observatorio/cifras", "/api/conversacion/aviso", "/api/oferta/ofertas", "/api/asistente/bienvenida"}  # observatorio: solo agregados; oferta: catálogo público con fuente (ADR 0016); aviso del chat (#23) y saludo de Don Dato (ADR 0015): texto curado, sin datos


def test_sin_sesion_no_se_sirve_ningun_dato(api):
    for ruta in rutas_de_lectura(api.app):
        if ruta not in RUTAS_PUBLICAS:
            assert api.get(ruta).status_code == 401, ruta


@pytest.mark.parametrize("cabecera", [
    {"X-Traza-Rol": "superadmin"},
    {"X-Traza-Rol": "entidad", "X-Traza-Usuario": "no-es-un-uuid"},
    {"X-Traza-Usuario": "9779a7af-efa4-54cd-bfcc-594ab8a1234c"},
])
def test_cabeceras_de_sesion_invalidas_o_incompletas(api, cabecera):
    assert api.get("/api/identidad/beneficiarios", headers=cabecera).status_code == 401


def test_cada_entidad_recibe_solo_su_padron(api, personas, ids):
    a = api.get("/api/identidad/beneficiarios", headers=cabeceras(personas["entidad_a"])).json()
    b = api.get("/api/identidad/beneficiarios", headers=cabeceras(personas["entidad_b"])).json()
    assert {ids.juan, ids.marta} <= {f["id"] for f in a["datos"]} and a["total"] == 35
    assert ids.pedro not in {f["id"] for f in a["datos"]}
    # La Fundación ve además el registro ciudadano que tomó; la Alcaldía, ninguno.
    assert {f["id"] for f in b["datos"]} == {ids.pedro, ids.b("lucia"), ids.b("diego_b"), ids.ciudadano1}
    assert not {ids.ciudadano1, ids.ciudadano2, ids.ciudadano3} & {f["id"] for f in a["datos"]}
    assert api.get(f"/api/identidad/beneficiarios/{ids.pedro}", headers=cabeceras(personas["entidad_a"])).status_code == 404
    assert api.get(f"/api/identidad/beneficiarios/{ids.pedro}", headers=cabeceras(personas["entidad_b"])).status_code == 200
    assert api.get("/api/identidad/beneficiarios/no-es-uuid", headers=cabeceras(personas["entidad_a"])).status_code == 404


@pytest.mark.usefixtures("llaves_de_ejemplo")  # el QR del comerciante (#24) se descifra con la llave de campos
def test_ninguna_respuesta_trae_seudonimo_version_de_llave_ni_contacto(api, personas):
    for persona in ("entidad_a", "entidad_b", "admin_a", "comerciante_a"):
        for ruta in rutas_de_lectura(api.app):
            cuerpo = api.get(ruta, headers=cabeceras(personas[persona]))
            assert cuerpo.status_code == 200, (persona, ruta)
            for campo in SENSIBLES:
                assert campo not in cuerpo.text, (persona, ruta, campo)


def test_un_entregador_solo_ve_sus_entregas_por_la_api(api, personas, ids):
    r = api.get("/api/entregas/entregas", headers=cabeceras(personas["entregador_a"])).json()
    assert [f["id"] for f in r["datos"]] == [ids.entregas[ids.juan]]
    assert api.get("/api/identidad/beneficiarios", headers=cabeceras(personas["entregador_a"])).json()["total"] == 0


def test_la_auditoria_la_ve_solo_un_administrador(api, personas):
    assert api.get("/api/auditoria/eventos", headers=cabeceras(personas["admin_a"])).json() == {"datos": [], "total": 0}
    assert api.get("/api/auditoria/eventos", headers=cabeceras(personas["entidad_a"])).json()["total"] == 0


def test_las_zonas_salen_como_geojson(api, personas):
    zonas = api.get("/api/observatorio/zonas", headers=cabeceras(personas["comerciante_a"])).json()
    assert zonas["total"] == 21 and zonas["datos"][0]["geom"]["type"] == "Polygon"


def test_la_sesion_simulada_se_puede_apagar(escribir_config, personas):
    escribir_config(seguridad__sesion_simulada=False)
    with TestClient(crear_app()) as cliente:
        assert cliente.get("/api/identidad/beneficiarios", headers=cabeceras(personas["entidad_a"])).status_code == 401


def test_el_cors_deja_pasar_las_cabeceras_de_sesion_simulada(api):
    respuesta = api.options(
        "/api/identidad/beneficiarios",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
                 "Access-Control-Request-Headers": "x-traza-rol, x-traza-usuario"},
    )
    assert respuesta.status_code == 204
    assert "x-traza-rol" in respuesta.headers["access-control-allow-headers"]


def test_el_estado_guardado_no_modifica_los_json_de_semilla(escribir_config, tmp_path, personas, ids):
    from app.nucleo.datos.semilla import DIR_SEMILLA

    antes = {p.name: p.read_bytes() for p in DIR_SEMILLA.glob("*.json")}
    escribir_config(datos__json_persistir=True, datos__json_ruta_estado=str(tmp_path / "estado" / "traza.json"))
    from app.nucleo import datos

    with datos.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("beneficiario", ids.marta, "prueba de persistencia")
    assert {p.name: p.read_bytes() for p in DIR_SEMILLA.glob("*.json")} == antes
    estado = json.loads((tmp_path / "estado" / "traza.json").read_text())
    assert list(estado["filas"]) == ["beneficiario"]
    assert configuracion.datos_json()["persistir"] is True


def test_el_esquema_openapi_solo_expone_los_parametros_publicos(api):
    for ruta, metodos in api.app.openapi()["paths"].items():
        for operacion in metodos.values():
            for parametro in operacion.get("parameters", []):
                assert not parametro["name"].startswith("_"), (ruta, parametro["name"])
    parametros = {p["name"] for p in api.app.openapi()["paths"]["/api/identidad/beneficiarios"]["get"]["parameters"]}
    assert parametros == {"incluir_anuladas"}
