"""Las rutas de escritura y lectura del recorrido de Juan, con sus códigos de error."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.puntaje import contrato as puntaje
from app.nucleo.claims import Claims

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

SENSIBLES = ("seudonimo_documento", "contacto_cifrado", "version_llave")
UBICACION = {"type": "Point", "coordinates": [-76.5309, 3.4512]}  # dentro de CALI-001


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def cab(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


def registro(**cambios):
    cuerpo = {"canal": "chat", "tipo_documento": "CC", "numero_documento": "FICTICIO777", "contacto": {"telefono": "3000000777"},
              "negocio": {"nombre": "Local nuevo (FICTICIO)", "actividad": "miscelánea", "ubicacion": UBICACION},
              "acepta_tratamiento": True}
    return {**cuerpo, **cambios}


@pytest.fixture
def juan_nuevo(ids):
    return Claims(uuid.uuid4(), uuid.UUID(ids.org_a), "comerciante")


def test_el_comerciante_se_registra_por_la_api_y_ve_lo_suyo(api, juan_nuevo, personas):
    r = api.post("/api/registro/registros", headers=cab(juan_nuevo), json=registro())
    assert r.status_code == 201
    cuerpo = r.json()
    assert cuerpo["zona_codigo"] == "CALI-001" and cuerpo["canal"] == "chat"
    assert "FICTICIO777" not in r.text and "3000000777" not in r.text
    perfil = api.get(f"/api/identidad/beneficiarios/{cuerpo['beneficiario_id']}", headers=cab(juan_nuevo))
    assert perfil.status_code == 200 and not set(SENSIBLES) & set(perfil.json())
    propios = api.get("/api/registro/negocios", headers=cab(juan_nuevo)).json()
    assert [n["id"] for n in propios["datos"]] == [cuerpo["negocio_id"]]
    # Ninguna entidad lo ve por defecto: no está en el padrón de ninguna.
    assert cuerpo["organizacion_id"] not in (str(personas["entidad_a"].organizacion_id), str(personas["entidad_b"].organizacion_id))
    for quien in ("entidad_a", "entidad_b"):
        de_la_entidad = api.get("/api/registro/negocios", headers=cab(personas[quien])).json()["datos"]
        assert cuerpo["negocio_id"] not in {n["id"] for n in de_la_entidad}
        assert api.get(f"/api/identidad/beneficiarios/{cuerpo['beneficiario_id']}", headers=cab(personas[quien])).status_code == 404
    # Una entidad lo toma y desde entonces lo ve; la otra sigue sin verlo.
    toma = api.post("/api/identidad/tomas", headers=cab(personas["entidad_b"]),
                    json={"beneficiario_id": cuerpo["beneficiario_id"], "motivo": "Figura en un archivo nuestro (FICTICIO)"})
    assert toma.status_code == 201
    de_b = api.get("/api/registro/negocios", headers=cab(personas["entidad_b"])).json()["datos"]
    assert cuerpo["negocio_id"] in {n["id"] for n in de_b}
    assert api.get(f"/api/identidad/beneficiarios/{cuerpo['beneficiario_id']}", headers=cab(personas["entidad_b"])).status_code == 200
    assert api.get(f"/api/identidad/beneficiarios/{cuerpo['beneficiario_id']}", headers=cab(personas["entidad_a"])).status_code == 404


@pytest.mark.parametrize("cuerpo,codigo", [
    (registro(acepta_tratamiento=False), 422),                      # nada se guarda sin aceptar el aviso
    (registro(canal="paloma"), 422),
    (registro(negocio={"nombre": "  "}), 422),
    (registro(tipo_documento="C"), 422),                            # tipo de documento inválido
    ({k: v for k, v in registro().items() if k != "negocio"}, 422),  # falta el negocio
])
def test_el_registro_propio_rechaza_lo_incompleto(api, juan_nuevo, cuerpo, codigo):
    assert api.post("/api/registro/registros", headers=cab(juan_nuevo), json=cuerpo).status_code == codigo
    assert api.get("/api/registro/negocios", headers=cab(juan_nuevo)).json()["total"] == 0, "no queda nada a medias"


def test_el_registro_propio_es_del_comerciante_y_no_se_repite(api, juan_nuevo, personas):
    assert api.post("/api/registro/registros", json=registro()).status_code == 401
    for quien in ("entidad_a", "entregador_a"):
        assert api.post("/api/registro/registros", headers=cab(personas[quien]), json=registro()).status_code == 403
    assert api.post("/api/registro/registros", headers=cab(juan_nuevo), json=registro()).status_code == 201
    assert api.post("/api/registro/registros", headers=cab(juan_nuevo), json=registro()).status_code == 409


def test_el_qr_lo_emite_el_dueno_y_resuelve_a_el(api, juan_nuevo, personas):
    b = api.post("/api/registro/registros", headers=cab(juan_nuevo), json=registro()).json()["beneficiario_id"]
    qr = api.post(f"/api/identidad/beneficiarios/{b}/qr", headers=cab(juan_nuevo))
    assert qr.status_code == 201
    assert b not in qr.json()["codigo"] and "FICTICIO777" not in qr.json()["codigo"] and "3000000777" not in qr.json()["codigo"]
    # Quien escanea es el entregador, que no necesita ver el padrón; una entidad que no tomó el registro no lo resuelve.
    resuelto = api.get(f"/api/identidad/qr/{qr.json()['codigo']}", headers=cab(personas["entregador_a"]))
    assert resuelto.status_code == 200 and resuelto.json()["beneficiario_id"] == b
    assert api.get(f"/api/identidad/qr/{qr.json()['codigo']}", headers=cab(personas["entidad_a"])).status_code == 404
    otro = Claims(uuid.uuid4(), juan_nuevo.organizacion_id, "comerciante")
    assert api.post(f"/api/identidad/beneficiarios/{b}/qr", headers=cab(otro)).status_code == 404
    assert api.post(f"/api/identidad/beneficiarios/{b}/qr").status_code == 401


def test_el_puntaje_por_la_api_trae_las_columnas_fijadas_y_solo_lo_ve_una_entidad(api, personas, ids):
    ruta = f"/api/puntaje/beneficiarios/{ids.b('z3-07')}"
    params = {"tipo_apoyo": "kit de alimentos", "programa_id": ids.programa("a3")}
    r = api.get(ruta, params=params, headers=cab(personas["entidad_a"]))
    assert r.status_code == 200
    assert tuple(r.json()) == puntaje.COLUMNAS and r.json()["probabilidad"] == pytest.approx(0.95)
    assert [m["tipo"] for m in r.json()["motivos"] if m["cuenta"]] == ["evidencia de otra entidad"]
    for quien in ("entregador_a", "comerciante_a"):
        assert api.get(ruta, params=params, headers=cab(personas[quien])).status_code == 403
    assert api.get(ruta, params=params).status_code == 401
    assert api.get(ruta, params={**params, "programa_id": ids.programa("b")}, headers=cab(personas["entidad_a"])).status_code == 404


def test_la_confirmacion_por_la_api_da_el_codigo_que_le_toca_a_cada_error(api, personas, ids):
    entrega = ids.entrega("a2", "z1-07")  # en camino, de Entregador Tres
    ruta = f"/api/entregas/entregas/{entrega}/confirmacion"
    qr = api.get(f"/api/identidad/beneficiarios/{ids.b('z1-07')}/qr", headers=cab(personas["entidad_a"])).json()["codigo"]
    ajeno = api.get(f"/api/identidad/beneficiarios/{ids.b('z1-08')}/qr", headers=cab(personas["entidad_a"])).json()["codigo"]
    tres = cab(personas["entregador_a3"])
    desconocido = api.post(ruta, json={"codigo_qr": "no-existe"}, headers=tres)
    assert desconocido.status_code == 409  # CA-5: igual que uno ajeno, para no revelar si el identificador existió
    assert api.post(ruta, json={"codigo_qr": ajeno}, headers=tres).status_code == 409
    assert api.post(ruta, json={"codigo_qr": qr}, headers=cab(personas["entregador_a2"])).status_code == 404  # no es suya
    assert api.post(ruta, json={"codigo_qr": qr}).status_code == 401
    primera = api.post(ruta, json={"codigo_qr": qr}, headers={**tres, "Idempotency-Key": "abc"})
    assert primera.status_code == 200 and primera.json()["estado"] == "confirmada"
    assert api.post(ruta, json={"codigo_qr": qr}, headers={**tres, "Idempotency-Key": "abc"}).json() == primera.json()
    assert api.post(ruta, json={"codigo_qr": qr}, headers={**tres, "Idempotency-Key": "otra"}).status_code == 409
    assert api.post(ruta, json={"codigo_qr": qr}, headers=tres).status_code == 409
    revocado = api.get(f"/api/identidad/beneficiarios/{ids.b('z1-06')}/qr", headers=cab(personas["entidad_a"])).json()["codigo"]
    assert api.post(f"/api/identidad/beneficiarios/{ids.b('z1-06')}/qr", headers=cab(personas["entidad_a"])).status_code == 201
    assert api.post(f"/api/entregas/entregas/{ids.entrega('a2', 'z1-07')}/confirmacion", json={"codigo_qr": revocado},
                    headers={**tres, "Idempotency-Key": "xyz"}).status_code == 409  # ya confirmada gana al revocado


def test_un_qr_revocado_da_403_por_la_api(api, personas, ids):
    qr = api.get(f"/api/identidad/beneficiarios/{ids.b('z1-07')}/qr", headers=cab(personas["entidad_a"])).json()["codigo"]
    api.post(f"/api/identidad/beneficiarios/{ids.b('z1-07')}/qr", headers=cab(personas["entidad_a"]))  # emite uno nuevo
    r = api.post(f"/api/entregas/entregas/{ids.entrega('a2', 'z1-07')}/confirmacion", json={"codigo_qr": qr},
                 headers=cab(personas["entregador_a3"]))
    assert r.status_code == 403


def test_el_entregador_cambia_el_estado_de_sus_entregas_por_la_api(api, personas, ids):
    ruta = f"/api/entregas/entregas/{ids.entrega('a2', 'z1-08')}/estado"
    dos = cab(personas["entregador_a2"])
    assert api.post(ruta, json={"estado": "en_camino"}, headers=dos).json()["estado"] == "en_camino"
    assert api.post(ruta, json={"estado": "confirmada"}, headers=dos).status_code == 403
    assert api.post(ruta, json={"estado": "en_camino"}, headers=cab(personas["entregador_a3"])).status_code == 404
    assert api.post(ruta, json={"estado": "volando"}, headers=dos).status_code == 422
    assert api.post(ruta, json={"estado": "programada"}, headers=dos).status_code == 403


def test_candidatos_inclusion_y_asignacion_por_la_api(api, personas, ids):
    alcaldia = cab(personas["entidad_a"])
    j = api.post("/api/entregas/jornadas", headers=alcaldia, json={
        "programa_id": ids.programa("a"), "zona_codigo": "CALI-002", "nombre": "Jornada nueva (FICTICIO)", "fecha": "2027-01-15"})
    assert j.status_code == 201
    jornada = j.json()["id"]
    candidatos = api.get(f"/api/entregas/jornadas/{jornada}/candidatos", headers=alcaldia).json()["datos"]
    assert {c["beneficiario_id"] for c in candidatos} >= {ids.marta}
    assert [c["probabilidad"] for c in candidatos] == sorted(c["probabilidad"] for c in candidatos)
    incluidas = api.post(f"/api/entregas/jornadas/{jornada}/entregas", headers=alcaldia, json={"beneficiario_ids": [ids.marta]})
    assert incluidas.status_code == 201 and incluidas.json()["datos"][0]["estado"] == "programada"
    entrega = incluidas.json()["datos"][0]["id"]
    asignada = api.post(f"/api/entregas/entregas/{entrega}/entregador", headers=alcaldia, json={"entregador_id": ids.entregador})
    assert asignada.status_code == 200 and asignada.json()["estado"] == "asignada"
    assert not set(SENSIBLES) & set(asignada.json())
    ya_no = api.get(f"/api/entregas/jornadas/{jornada}/candidatos", headers=alcaldia).json()["datos"]
    assert ids.marta not in {c["beneficiario_id"] for c in ya_no}
    # Lo que no es de la entidad: el entregador no arma jornadas ni ve candidatos.
    assert api.get(f"/api/entregas/jornadas/{jornada}/candidatos", headers=cab(personas["entregador_a"])).status_code == 403
    assert api.post(f"/api/entregas/jornadas/{jornada}/entregas", headers=cab(personas["entregador_a"]),
                    json={"beneficiario_ids": [ids.juan]}).status_code == 403
    assert api.post(f"/api/entregas/jornadas/{jornada}/entregas", headers=alcaldia, json={"beneficiario_ids": [ids.pedro]}).status_code == 404


def test_las_coincidencias_por_la_api_no_traen_ids_internos(api, personas):
    contenido = b"Cedula,Ciudad,Tipo de ayuda,Fecha entrega\n1000000125,Cali,kit de alimentos,2026-11-20\n"
    from app.modulos.ingesta import contrato as ingesta
    from app.nucleo import datos

    with datos.sesion(personas["entidad_a"]) as s:
        importacion = ingesta.importar_archivo(s, nombre_archivo="nueva_ficticia.csv", contenido=contenido, certeza_fuente=0.7)
    r = api.get(f"/api/conciliacion/importaciones/{importacion}/coincidencias", headers=cab(personas["entidad_a"]))
    assert r.status_code == 200 and r.json()["total"] == 1
    c = r.json()["datos"][0]
    assert c["banda"] == "muy alta" and "registro_ayuda_id" not in c and "organizacion_id" not in c
    assert api.post(f"/api/conciliacion/coincidencias/{c['id']}/resolucion", headers=cab(personas["entidad_a"]),
                    json={"resolucion": "confirmada"}).json()["estado"] == "confirmada"
    assert api.post(f"/api/conciliacion/coincidencias/{c['id']}/resolucion", headers=cab(personas["entidad_a"]),
                    json={"resolucion": "rechazada"}).status_code == 409
    assert api.post(f"/api/conciliacion/coincidencias/{c['id']}/resolucion", headers=cab(personas["entregador_a"]),
                    json={"resolucion": "confirmada"}).status_code == 403


def test_la_importacion_por_la_api_recibe_el_archivo_y_resume_sin_datos_personales(api, personas):
    from app.nucleo.datos.semilla import DIR_SEMILLA

    nombre = "fundacion_esperanza_diciembre_ficticio.csv"
    contenido = (DIR_SEMILLA / "archivos" / nombre).read_bytes()
    fundacion = cab(personas["entidad_b"])
    previa = api.post("/api/ingesta/previsualizaciones", headers=fundacion, files={"archivo": (nombre, contenido, "text/csv")})
    assert previa.status_code == 200 and previa.json()["filas_validas"] == 6
    assert "1000000003" not in previa.text and "Pedro" not in previa.text, "solo la forma de las celdas"
    r = api.post("/api/ingesta/importaciones", headers=fundacion, data={"certeza_fuente": "0.8"},
                 files={"archivo": (nombre, contenido, "text/csv")})
    assert r.status_code == 201
    cuerpo = r.json()
    assert (cuerpo["guardadas"], cuerpo["con_problemas"]) == (6, 8) and cuerpo["filas_con_problemas"][0]["motivos"]
    assert "1000000003" not in r.text and "3000000003" not in r.text
    otra_vez = api.post("/api/ingesta/importaciones", headers=fundacion, data={"certeza_fuente": "0.8"},
                        files={"archivo": (nombre, contenido, "text/csv")}).json()
    assert otra_vez["importacion_id"] == cuerpo["importacion_id"] and otra_vez["guardadas"] == 0 and otra_vez["ya_existian"] == 6
    registros = api.get("/api/ingesta/registros-ayuda", headers=fundacion).json()["datos"]
    assert sum(1 for x in registros if x["archivo_origen"] == nombre) == 6 + 1  # más el de la semilla con ese mismo nombre
    assert not set(SENSIBLES) & set(registros[0])


def test_la_importacion_por_la_api_rechaza_lo_que_no_corresponde(api, personas):
    archivo = {"archivo": ("datos.csv", b"Ciudad,Tipo de ayuda\nCali,kit de alimentos\n", "text/csv")}
    assert api.post("/api/ingesta/importaciones", data={"certeza_fuente": "0.8"}, files=archivo).status_code == 401
    for quien in ("entregador_a", "comerciante_a"):
        assert api.post("/api/ingesta/importaciones", headers=cab(personas[quien]), data={"certeza_fuente": "0.8"},
                        files=archivo).status_code == 403
    alcaldia = cab(personas["entidad_a"])
    assert api.post("/api/ingesta/importaciones", headers=alcaldia, data={"certeza_fuente": "1.5"}, files=archivo).status_code == 422
    assert api.post("/api/ingesta/importaciones", headers=alcaldia, data={"certeza_fuente": "0.8"},
                    files={"archivo": ("datos.pdf", b"%PDF-1.4", "application/pdf")}).status_code == 422
    assert api.post("/api/ingesta/importaciones", headers=alcaldia, data={"certeza_fuente": "0.8"}).status_code == 422
    grande = {"archivo": ("grande.csv", b"x" * (10 * 1024 * 1024 + 10), "text/csv")}
    assert api.post("/api/ingesta/importaciones", headers=alcaldia, data={"certeza_fuente": "0.8"}, files=grande).status_code == 413
