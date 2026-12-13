"""Ruta pública del observatorio y geometría versionada (issue #20, Parte 1).

Fija lo que consume la interfaz: caché pública sin cookie, totales por ciudad con la supresión
aplicada, la versión de la geometría del corte igual a la del sitio y los mismos identificadores
de zona en el GeoJSON y en la tabla (CA-24).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.observatorio import geometria
from app.nucleo.datos.semilla import leer_semilla

ZONAS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "zonas"
SUPRIMIDAS = {"menos de 5", "reservado"}


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def test_el_corte_publico_se_cachea_un_intervalo_y_no_pone_cookies(api):
    r = api.get("/api/observatorio/cifras")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "public, max-age=60"
    assert "set-cookie" not in r.headers


def test_el_corte_trae_totales_por_ciudad_con_la_supresion_aplicada(api):
    corte = api.get("/api/observatorio/cifras").json()
    assert corte["ciudades"], "faltan los totales por ciudad"
    desgloses = [f["valor"] for c in corte["ciudades"] for filas in c.get("desgloses", {}).values() for f in filas]
    for fila in [*corte["datos"], *corte["ciudades"]]:
        for clave, valor in fila.items():
            if clave in ("zona_codigo", "ciudad", "desgloses"):
                continue
            assert valor in SUPRIMIDAS or (isinstance(valor, int) and (valor == 0 or valor >= corte["k"])), (clave, valor)
    for valor in desgloses:
        assert valor in SUPRIMIDAS or (isinstance(valor, int) and valor >= corte["k"]), valor


def test_la_geometria_del_corte_es_la_que_sirve_el_sitio(api):
    corte = api.get("/api/observatorio/cifras").json()
    sitio = json.loads((ZONAS / "version.json").read_text(encoding="utf-8"))["version"]
    assert corte["geometria"] == sitio, "regenere frontend/src/zonas con scripts/exportar_zonas.py"


def test_los_archivos_de_geometria_son_los_que_genera_el_script():
    textos = geometria.textos(leer_semilla()["zona"])
    for nombre, texto in textos.items():
        assert (ZONAS / nombre).read_text(encoding="utf-8") == texto, f"{nombre} desactualizado"


def test_los_identificadores_del_geojson_son_los_de_la_tabla_de_zonas():
    """CA-24: el conjunto de identificadores de cada ciudad coincide con la tabla."""
    por_ciudad: dict[str, set[str]] = {}
    for z in leer_semilla()["zona"]:
        if not z.get("anulado_en"):
            por_ciudad.setdefault(geometria.nombre_de_ciudad(z["ciudad"]), set()).add(z["codigo"])
    for ciudad, codigos in por_ciudad.items():
        g = json.loads((ZONAS / f"{ciudad}.geojson").read_text(encoding="utf-8"))
        assert {f["properties"]["zona_codigo"] for f in g["features"]} == codigos


def test_la_respuesta_publica_no_trae_identificadores_ni_coordenadas(api):
    texto = api.get("/api/observatorio/cifras").text
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", texto)
    assert "coordinates" not in texto and "seudonimo" not in texto and "telefono" not in texto
