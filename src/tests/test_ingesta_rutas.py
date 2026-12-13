"""Pruebas de las rutas de la ingesta con el contrato real (issue [15] #15).

Datos ficticios. Cada prueba va por la API con las cabeceras de la sesión simulada.
"""

from __future__ import annotations

import json
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.ingesta.limites import MAX_BYTES_ARCHIVO
from app.nucleo.claims import Claims

from .ayuda_ingesta import construir_csv, construir_xlsx

# --- CONSTANTS ------------------------------------------------------------

ENCABEZADOS = ["Cédula", "Nombre completo", "Celular", "Ciudad", "Tipo de ayuda", "Fecha entrega"]
PERSONAL = ("1099000001", "Persona Ficticia 1", "3105500001")


# --- HELPERS --------------------------------------------------------------

@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


# Headers of the simulated session of a person.
def cab(claims: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(claims.usuario_id), "X-Traza-Organizacion": str(claims.organizacion_id), "X-Traza-Rol": claims.rol or ""}


# A fictitious data row.
def _fila(numero: int, **cambios: str) -> list[str]:
    fila = [f"10990{numero:05d}", f"Persona Ficticia {numero}", f"31055{numero:05d}", "Cali", "kit de alimentos", "2026-12-01"]
    for clave, valor in cambios.items():
        fila[int(clave.removeprefix("c"))] = valor
    return fila


# The multipart body of an upload.
def _archivo(nombre: str, contenido: bytes) -> dict:
    return {"archivo": (nombre, contenido, "application/octet-stream")}


# --- PREVIEW --------------------------------------------------------------

# The preview takes the sheet, the header answer and the mapping edits as form fields.
def test_la_vista_previa_recibe_hoja_encabezado_y_mapeo(api, personas):
    libro = construir_xlsx({"Uno": [ENCABEZADOS, _fila(1)], "Dos": [["Cédula", "Ciudad", "Rubro"], ["1099000001", "Cali", "kit de alimentos"]]})
    cabeceras = cab(personas["entidad_a"])
    sin_hoja = api.post("/api/ingesta/previsualizaciones", headers=cabeceras, files=_archivo("libro.xlsx", libro))
    assert sin_hoja.status_code == 200 and sin_hoja.json()["estado"] == "requiere_hoja" and sin_hoja.json()["hojas"] == ["Uno", "Dos"]
    con_hoja = api.post("/api/ingesta/previsualizaciones", headers=cabeceras, data={"hoja": "Dos"}, files=_archivo("libro.xlsx", libro)).json()
    assert con_hoja["hoja"] == "Dos" and con_hoja["sin_mapear"] == ["Rubro"] and con_hoja["filas_listas"] == 0
    editada = api.post(
        "/api/ingesta/previsualizaciones", headers=cabeceras, data={"hoja": "Dos", "mapeo": json.dumps({"2": "tipo_apoyo"})},
        files=_archivo("libro.xlsx", libro),
    ).json()
    assert editada["sin_mapear"] == [] and editada["filas_listas"] == 1 and editada["mapeo"][2]["origen"] == "persona"
    sin_encabezado = construir_csv([["1099000001", "3105500001", "2026-12-01", "150000"], ["1099000002", "3105500002", "2026-12-02", "300000"]])
    asi = api.post("/api/ingesta/previsualizaciones", headers=cabeceras, files=_archivo("a.csv", sin_encabezado)).json()
    assert asi["estado"] == "requiere_confirmacion_de_encabezado"
    resuelto = api.post(
        "/api/ingesta/previsualizaciones", headers=cabeceras, data={"primera_fila_es_encabezado": "false"}, files=_archivo("a.csv", sin_encabezado)
    ).json()
    assert resuelto["estado"] == "listo" and resuelto["filas_leidas"] == 2


# The preview shows shapes and counts, never the personal data of the file.
def test_la_vista_previa_no_devuelve_datos_personales(api, personas):
    contenido = construir_csv([ENCABEZADOS, _fila(1), _fila(2, c3="")])
    r = api.post("/api/ingesta/previsualizaciones", headers=cab(personas["entidad_a"]), files=_archivo("p.csv", contenido))
    assert r.status_code == 200 and (r.json()["filas_listas"], r.json()["filas_por_revisar"]) == (1, 1)
    assert not any(dato in r.text for dato in PERSONAL)


# A bad mapping (not JSON, not an object, unknown column) is a 422 with its reason.
@pytest.mark.parametrize("mapeo", ["no es json", "[1, 2]", json.dumps({"99": "ciudad"}), json.dumps({"0": "campo_que_no_existe"})])
def test_un_mapeo_invalido_es_422(api, personas, mapeo):
    r = api.post(
        "/api/ingesta/previsualizaciones", headers=cab(personas["entidad_a"]), data={"mapeo": mapeo},
        files=_archivo("p.csv", construir_csv([ENCABEZADOS, _fila(1)])),
    )
    assert r.status_code == 422 and r.json()["detail"]


# --- IMPORT ---------------------------------------------------------------

# The import saves with the mapping the person left, summarizes the rest and does not duplicate when repeated.
def test_la_importacion_guarda_con_el_mapeo_editado_y_resume_sin_datos_personales(api, personas):
    contenido = construir_csv([["Cédula", "Ciudad", "Rubro"], ["1099000001", "Cali", "kit de alimentos"], ["1099000002", "Cali", ""]])
    cabeceras, datos = cab(personas["entidad_a"]), {"certeza_fuente": "0.85", "mapeo": json.dumps({"2": "tipo_apoyo"})}
    r = api.post("/api/ingesta/importaciones", headers=cabeceras, data=datos, files=_archivo("rubro.csv", contenido))
    assert r.status_code == 201
    cuerpo = r.json()
    assert (cuerpo["guardadas"], cuerpo["filas_por_revisar"], cuerpo["estado"]) == (1, 1, "confirmada")
    assert cuerpo["certeza_de_la_fuente"] == 0.85 and cuerpo["filas_con_problemas"] == [{"fila": 2, "estado": "por_revisar", "motivos": ["Falta el tipo de apoyo."]}]
    assert "organizacion_id" not in cuerpo and "suma_de_verificacion" not in cuerpo and "1099000001" not in r.text
    otra = api.post("/api/ingesta/importaciones", headers=cabeceras, data=datos, files=_archivo("rubro.csv", contenido)).json()
    assert otra["importacion_id"] == cuerpo["importacion_id"] and (otra["guardadas"], otra["ya_existian"]) == (0, 1)
    registros = api.get("/api/ingesta/registros-ayuda", headers=cabeceras).json()["datos"]
    assert sum(1 for x in registros if x["archivo_origen"] == "rubro.csv") == 1


# What is still undecided is a 422 that says what to decide, and nothing is saved.
def test_la_importacion_con_algo_sin_decidir_es_422_y_no_guarda(api, personas):
    libro = construir_xlsx({"Uno": [ENCABEZADOS, _fila(1)], "Dos": [ENCABEZADOS, _fila(2)]})
    cabeceras = cab(personas["entidad_a"])
    antes = api.get("/api/ingesta/registros-ayuda", headers=cabeceras).json()["total"]
    r = api.post("/api/ingesta/importaciones", headers=cabeceras, data={"certeza_fuente": "0.8"}, files=_archivo("libro.xlsx", libro))
    assert r.status_code == 422 and "Uno, Dos" in r.json()["detail"]
    ok = api.post("/api/ingesta/importaciones", headers=cabeceras, data={"certeza_fuente": "0.8", "hoja": "Dos"}, files=_archivo("libro.xlsx", libro))
    assert ok.status_code == 201 and ok.json()["hoja"] == "Dos" and ok.json()["guardadas"] == 1
    assert api.get("/api/ingesta/registros-ayuda", headers=cabeceras).json()["total"] == antes + 1


# --- SUMMARY AND DISCARD ----------------------------------------------------

# The summary is read by its organization only; another entity gets a 404.
def test_el_resumen_lo_ve_solo_su_organizacion(api, personas):
    contenido = construir_csv([ENCABEZADOS, _fila(1)])
    creada = api.post("/api/ingesta/importaciones", headers=cab(personas["entidad_a"]), data={"certeza_fuente": "0.8"}, files=_archivo("r.csv", contenido)).json()
    propia = api.get(f"/api/ingesta/importaciones/{creada['importacion_id']}", headers=cab(personas["entidad_a"]))
    assert propia.status_code == 200 and propia.json()["guardadas"] == 1 and not any(dato in propia.text for dato in PERSONAL)
    assert api.get(f"/api/ingesta/importaciones/{creada['importacion_id']}", headers=cab(personas["entidad_b"])).status_code == 404
    assert api.get(f"/api/ingesta/importaciones/{uuid.uuid4()}", headers=cab(personas["entidad_a"])).status_code == 404
    assert api.get(f"/api/ingesta/importaciones/{creada['importacion_id']}").status_code == 401


# The summary is for the people of the entity: a merchant or a deliverer of the same organization gets a 403.
def test_el_resumen_no_lo_leen_el_comerciante_ni_el_entregador_de_la_misma_organizacion(api, personas):
    contenido = construir_csv([ENCABEZADOS, _fila(1)])
    creada = api.post("/api/ingesta/importaciones", headers=cab(personas["entidad_a"]), data={"certeza_fuente": "0.8"}, files=_archivo("p.csv", contenido)).json()
    ruta = f"/api/ingesta/importaciones/{creada['importacion_id']}"
    for quien in ("comerciante_a", "entregador_a"):
        assert api.get(ruta, headers=cab(personas[quien])).status_code == 403, quien
    consulta = Claims(personas["entidad_a"].usuario_id, personas["entidad_a"].organizacion_id, "consulta")
    assert api.get(ruta, headers=cab(consulta)).status_code == 200


# The same content under another name asks for a yes (CL-13); with it, the file is saved again.
def test_el_mismo_contenido_con_otro_nombre_pide_confirmar_la_repeticion(api, personas):
    contenido = construir_csv([ENCABEZADOS, _fila(1)])
    cabeceras = cab(personas["entidad_a"])
    datos = {"certeza_fuente": "0.8"}
    api.post("/api/ingesta/importaciones", headers=cabeceras, data=datos, files=_archivo("uno.csv", contenido))
    sin_si = api.post("/api/ingesta/importaciones", headers=cabeceras, data=datos, files=_archivo("dos.csv", contenido))
    assert sin_si.status_code == 409 and "confirme la repetición" in sin_si.json()["detail"]
    con_si = api.post("/api/ingesta/importaciones", headers=cabeceras, data={**datos, "confirmar_repeticion": "true"}, files=_archivo("dos.csv", contenido))
    assert con_si.status_code == 201 and con_si.json()["guardadas"] == 1


# Discarding annuls the records with the reason; it needs a reason and the right person.
def test_el_descarte_anula_los_registros_y_pide_motivo_y_permiso(api, personas):
    contenido = construir_csv([ENCABEZADOS, _fila(1), _fila(2)])
    cabeceras = cab(personas["entidad_a"])
    creada = api.post("/api/ingesta/importaciones", headers=cabeceras, data={"certeza_fuente": "0.8"}, files=_archivo("d.csv", contenido)).json()
    ruta = f"/api/ingesta/importaciones/{creada['importacion_id']}/descarte"
    assert api.post(ruta, headers=cabeceras, json={"motivo": "  "}).status_code == 422
    assert api.post(ruta, headers=cab(personas["entregador_a"]), json={"motivo": "x"}).status_code == 403
    assert api.post(ruta, headers=cab(personas["entidad_b"]), json={"motivo": "x"}).status_code == 404
    hecho = api.post(ruta, headers=cabeceras, json={"motivo": "Archivo equivocado"})
    assert hecho.status_code == 200 and hecho.json()["estado"] == "descartada" and hecho.json()["anuladas"] == 2
    assert api.get(f"/api/ingesta/importaciones/{creada['importacion_id']}", headers=cabeceras).json()["estado"] == "descartada"
    registros = api.get("/api/ingesta/registros-ayuda", headers=cabeceras).json()["datos"]
    assert not any(x["archivo_origen"] == "d.csv" for x in registros)
    # Discarding does not lock the file: the same file is a new import with its own records.
    de_nuevo = api.post("/api/ingesta/importaciones", headers=cabeceras, data={"certeza_fuente": "0.8"}, files=_archivo("d.csv", contenido))
    assert de_nuevo.status_code == 201 and de_nuevo.json()["importacion_id"] != creada["importacion_id"] and de_nuevo.json()["guardadas"] == 2
    registros = api.get("/api/ingesta/registros-ayuda", headers=cabeceras).json()["datos"]
    assert sum(1 for x in registros if x["archivo_origen"] == "d.csv") == 2


# --- LIMITS AND PERMISSION --------------------------------------------------

# CA-19: exactly 10 MiB gets in; one byte more is a 413 with the canonical text and creates nothing.
def test_diez_mib_exactos_entran_y_un_byte_mas_es_413_con_su_texto(api, personas):
    base = construir_csv([ENCABEZADOS, _fila(1)])
    faltan = MAX_BYTES_ARCHIVO - len(base)
    exacto = base + b"\n" + (b" " * 999 + b"\n") * ((faltan - 1) // 1000) + b" " * ((faltan - 1) % 1000)
    cabeceras = cab(personas["entidad_a"])
    assert len(exacto) == MAX_BYTES_ARCHIVO
    assert api.post("/api/ingesta/previsualizaciones", headers=cabeceras, files=_archivo("e.csv", exacto)).status_code == 200
    r = api.post("/api/ingesta/importaciones", headers=cabeceras, data={"certeza_fuente": "0.8"}, files=_archivo("e.csv", exacto + b" "))
    assert r.status_code == 413 and r.json()["detail"] == "El archivo supera el tamaño máximo de 10 MiB."


# CL-1, CL-2 and CL-11 through the API.
def test_los_rechazos_de_formato_vacio_y_permiso(api, personas):
    cabeceras = cab(personas["entidad_a"])
    pdf = api.post("/api/ingesta/previsualizaciones", headers=cabeceras, files=_archivo("x.pdf", b"%PDF-1.4"))
    assert pdf.status_code == 422 and pdf.json()["detail"] == "Solo se admiten archivos .csv y .xlsx."
    vacio = api.post("/api/ingesta/previsualizaciones", headers=cabeceras, files=_archivo("x.csv", construir_csv([ENCABEZADOS])))
    assert vacio.status_code == 422 and vacio.json()["detail"] == "El archivo no tiene filas para importar."
    for quien in ("entregador_a", "comerciante_a"):
        r = api.post("/api/ingesta/previsualizaciones", headers=cab(personas[quien]), files=_archivo("x.csv", construir_csv([ENCABEZADOS, _fila(1)])))
        assert r.status_code == 403
    assert api.post("/api/ingesta/previsualizaciones", files=_archivo("x.csv", b"a,b")).status_code == 401
