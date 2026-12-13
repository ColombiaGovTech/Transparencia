"""Enlace de acceso de un solo uso y creación de la clave (issue #12, CA-25 y CL-9).

Corre contra los dos backends con el entorno de `test_sesion.py` (la API sobre JSON o
sobre PostgreSQL, que se salta si no hay base). Todo es ficticio: el teléfono usa el
prefijo 399, que no está asignado.
"""

from __future__ import annotations

import base64
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from app.modulos.identidad import contrato
from app.nucleo import datos
from app.nucleo import sesion as sesion_nucleo
from app.nucleo.sesion import MENSAJE_ENLACE_INVALIDO, MENSAJE_RECHAZO

from .test_sesion import COMERCIANTE, cookies_puestas, entorno  # noqa: F401  (fixture)

TELEFONO = "3990000077"
OTRO_TELEFONO = "3990000078"
RUTA_ENLACE = "/api/identidad/enlace"
RUTA_CLAVE = "/api/identidad/clave"


def nuevo_comerciante(personas, nombre: str = "María Nueva (FICTICIO)") -> str:
    """Membresía de comerciante sin cuenta, como la deja el registro por WhatsApp."""
    usuario = str(uuid.uuid4())
    admin = personas["admin_a"]
    with datos.sesion(admin) as s:
        s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": usuario, "organizacion_id": str(admin.organizacion_id),
            "rol": "comerciante", "nombre_visible": nombre,
        })
    return usuario


def emitir(personas, usuario: str, telefono: str = TELEFONO, quien: str = "entidad_a") -> sesion_nucleo.EnlaceEmitido:
    with datos.sesion(personas[quien]) as s:
        return contrato.emitir_enlace_de_acceso(s, usuario_id=uuid.UUID(usuario), telefono=telefono)


def usar(api, valor: str, **kw):
    return api.post(RUTA_ENLACE, json={"enlace": valor}, **kw)


def envejecer(ent, delta: timedelta) -> None:
    """Pasa el tiempo también para los enlaces (el entorno de test_sesion envejece cuentas y sesiones)."""
    if ent.backend == "postgres":
        with ent._base.admin() as conn:
            conn.execute("UPDATE traza.enlace_acceso SET creado_en = creado_en - %s, vence_en = vence_en - %s"
                         " WHERE usado_en IS NULL AND anulado_en IS NULL", (delta, delta))
    ent.envejecer(delta)


def acciones(ent) -> list[str]:
    return [f["accion"] for f in ent.auditoria()]


# ------------------------------------------------------------------- CA-25

def test_el_enlace_abre_la_sesion_del_comerciante_y_lo_lleva_a_crear_su_clave(entorno, personas):
    usuario = nuevo_comerciante(personas)
    enlace = emitir(personas, usuario)
    assert enlace.vence_en - datetime_de(entorno) == timedelta(hours=24)
    r = usar(entorno.api, enlace.valor)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["rol"] == "comerciante" and cuerpo["usuario_id"] == usuario
    assert cuerpo["debe_crear_clave"] is True
    assert "__Host-traza-sesion" in cookies_puestas(r)
    assert r.headers["cache-control"] == "no-store"
    # Recargar la interfaz conserva la indicación de crear la clave.
    assert entorno.api.get("/api/identidad/sesion").json()["debe_crear_clave"] is True
    assert {"acceso.enlace_emitido", "acceso.enlace_usado"} <= set(acciones(entorno))


def datetime_de(ent):
    """La hora de emisión según el backend (reloj de la prueba en JSON, la base en PostgreSQL)."""
    if ent.backend == "json":
        return ent._reloj.ahora
    with ent._base.admin() as conn:
        return conn.execute("SELECT max(creado_en) FROM traza.enlace_acceso").fetchone()[0]


def test_un_get_no_gasta_el_enlace(entorno, personas):
    """La vista previa de WhatsApp abre los enlaces con GET: no debe consumirlo."""
    enlace = emitir(personas, nuevo_comerciante(personas))
    for intento in (
        lambda: entorno.api.get(RUTA_ENLACE, params={"enlace": enlace.valor}),
        lambda: entorno.api.head(RUTA_ENLACE, params={"enlace": enlace.valor}),
        lambda: entorno.api.get(f"{RUTA_ENLACE}/{enlace.valor}"),
    ):
        r = intento()
        assert r.status_code in (404, 405), r.status_code
        assert "set-cookie" not in r.headers
    assert usar(entorno.api, enlace.valor).status_code == 200


def test_un_segundo_uso_se_rechaza(entorno, personas):
    enlace = emitir(personas, nuevo_comerciante(personas))
    assert usar(entorno.api, enlace.valor).status_code == 200
    entorno.api.cookies.clear()
    r = usar(entorno.api, enlace.valor)
    assert r.status_code == 401 and r.json()["detail"] == MENSAJE_ENLACE_INVALIDO
    assert "set-cookie" not in r.headers
    assert "acceso.enlace_rechazado" in acciones(entorno)


def test_un_enlace_vencido_se_rechaza(entorno, personas):
    enlace = emitir(personas, nuevo_comerciante(personas))
    envejecer(entorno, timedelta(hours=24, minutes=1))
    r = usar(entorno.api, enlace.valor)
    assert r.status_code == 401 and r.json()["detail"] == MENSAJE_ENLACE_INVALIDO


def test_un_enlace_nuevo_reemplaza_al_anterior(entorno, personas):
    usuario = nuevo_comerciante(personas)
    viejo = emitir(personas, usuario)
    nuevo = emitir(personas, usuario)
    assert usar(entorno.api, viejo.valor).status_code == 401
    assert usar(entorno.api, nuevo.valor).status_code == 200


@pytest.mark.parametrize("valor", ["", "x", "v1.", "v9.AAAA", "v1." + "A" * 43, "v1.%%%"])
def test_un_enlace_mal_formado_o_inexistente_se_rechaza_igual(entorno, valor):
    r = usar(entorno.api, valor)
    assert r.status_code in (401, 422)
    if r.status_code == 401:
        assert r.json()["detail"] == MENSAJE_ENLACE_INVALIDO


def test_usar_el_enlace_desde_otro_sitio_se_rechaza(entorno, personas):
    enlace = emitir(personas, nuevo_comerciante(personas))
    r = usar(entorno.api, enlace.valor, headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403
    assert usar(entorno.api, enlace.valor).status_code == 200


def test_dos_usos_simultaneos_abren_una_sola_sesion(entorno, personas):
    enlace = emitir(personas, nuevo_comerciante(personas))

    def intentar(_):
        try:
            sesion_nucleo.consumir_enlace(enlace.valor, ip="203.0.113.7")
            return True
        except sesion_nucleo.EnlaceInvalido:
            return False

    with ThreadPoolExecutor(max_workers=6) as ex:
        resultados = list(ex.map(intentar, range(6)))
    assert resultados.count(True) == 1


def test_en_la_base_no_queda_el_enlace_ni_el_telefono_en_claro(entorno, personas):
    enlace = emitir(personas, nuevo_comerciante(personas))
    crudo = base64.urlsafe_b64decode(enlace.valor.split(".", 1)[1] + "==")
    if entorno.backend == "json":
        guardado = json.dumps(list(datos.almacen()._enlaces.values()), default=str)
    else:
        with entorno._base.admin() as conn:
            guardado = " ".join(r[0] for r in conn.execute("SELECT to_jsonb(e)::text FROM traza.enlace_acceso e"))
    for prohibido in (enlace.valor, enlace.valor.split(".", 1)[1], base64.b64encode(crudo).decode(), TELEFONO):
        assert prohibido not in guardado
    assert enlace.valor not in repr(enlace), "el valor no sale en registros ni trazas"


# ------------------------------------------------------- quién puede emitir

@pytest.mark.parametrize("quien", ["entidad_b", "entregador_a", "comerciante_a"])
def test_solo_la_organizacion_del_comerciante_emite_su_enlace(entorno, personas, quien):
    usuario = nuevo_comerciante(personas)
    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):
        emitir(personas, usuario, quien=quien)


def test_el_admin_tambien_emite(entorno, personas):
    usuario = nuevo_comerciante(personas)
    assert usar(entorno.api, emitir(personas, usuario, quien="admin_a").valor).status_code == 200


def test_sin_claims_no_se_emite(entorno, personas):
    usuario = nuevo_comerciante(personas)
    from app.nucleo.claims import SIN_CLAIMS

    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):
        with datos.sesion(SIN_CLAIMS) as s:
            contrato.emitir_enlace_de_acceso(s, usuario_id=uuid.UUID(usuario), telefono=TELEFONO)


def test_no_se_emite_para_quien_no_es_comerciante_ni_para_quien_ya_tiene_clave(entorno, personas):
    analista = str(personas["entidad_a"].usuario_id)
    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):
        emitir(personas, analista)
    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):
        emitir(personas, COMERCIANTE, telefono=OTRO_TELEFONO)  # Juan ya tiene clave


def test_el_telefono_de_otra_cuenta_no_se_reutiliza(entorno, personas):
    usuario = nuevo_comerciante(personas)
    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):
        emitir(personas, usuario, telefono="3990000001")  # el de Juan


# ------------------------------------------------------- crear la clave (CL-9)

def _entrar_por_enlace(entorno, personas, telefono: str = TELEFONO) -> tuple[str, str]:
    usuario = nuevo_comerciante(personas)
    r = usar(entorno.api, emitir(personas, usuario, telefono=telefono).valor)
    assert r.status_code == 200
    return usuario, r.json()["csrf"]


def test_crear_la_clave_y_despues_entrar_con_telefono_y_clave(entorno, personas):
    usuario, csrf = _entrar_por_enlace(entorno, personas)
    r = entorno.api.post(RUTA_CLAVE, json={"clave": "258147"}, headers={"x-csrf-token": csrf})
    assert r.status_code == 204, r.text
    assert entorno.api.get("/api/identidad/sesion").json()["debe_crear_clave"] is False
    entorno.api.cookies.clear()
    r = entorno.api.post("/api/identidad/sesion", json={"tipo": "telefono", "identificador": TELEFONO, "clave": "258147"})
    assert r.status_code == 200 and r.json()["usuario_id"] == usuario
    assert "acceso.clave_creada" in acciones(entorno)


def test_la_clave_no_se_crea_dos_veces(entorno, personas):
    _, csrf = _entrar_por_enlace(entorno, personas)
    assert entorno.api.post(RUTA_CLAVE, json={"clave": "258147"}, headers={"x-csrf-token": csrf}).status_code == 204
    r = entorno.api.post(RUTA_CLAVE, json={"clave": "369258"}, headers={"x-csrf-token": csrf})
    assert r.status_code == 409
    entorno.api.cookies.clear()
    r = entorno.api.post("/api/identidad/sesion", json={"tipo": "telefono", "identificador": TELEFONO, "clave": "369258"})
    assert r.status_code == 401


def test_crear_la_clave_exige_csrf(entorno, personas):
    _entrar_por_enlace(entorno, personas)
    for cabeceras in ({}, {"x-csrf-token": "otro"}):
        assert entorno.api.post(RUTA_CLAVE, json={"clave": "258147"}, headers=cabeceras).status_code == 403
    assert entorno.api.get("/api/identidad/sesion").json()["debe_crear_clave"] is True


def test_crear_la_clave_exige_sesion(entorno):
    assert entorno.api.post(RUTA_CLAVE, json={"clave": "258147"}).status_code == 401


@pytest.mark.parametrize("clave", ["111111", "123456", "654321", "012345", "987654", "12345", "1234567", "12a456", ""])
def test_una_clave_con_digitos_iguales_seguidos_o_mal_formada_se_rechaza(entorno, personas, clave):
    _, csrf = _entrar_por_enlace(entorno, personas)
    r = entorno.api.post(RUTA_CLAVE, json={"clave": clave}, headers={"x-csrf-token": csrf})
    assert r.status_code == 422
    assert entorno.api.get("/api/identidad/sesion").json()["debe_crear_clave"] is True


def test_quien_ya_tiene_clave_no_la_cambia_por_aqui(entorno):
    r = entorno.api.post("/api/identidad/sesion", json={"tipo": "telefono", "identificador": "3990000001", "clave": "246813"})
    assert r.status_code == 200 and r.json()["debe_crear_clave"] is False
    r = entorno.api.post(RUTA_CLAVE, json={"clave": "258147"}, headers={"x-csrf-token": r.json()["csrf"]})
    assert r.status_code == 409


def test_sin_clave_no_se_entra_con_telefono_y_clave(entorno, personas):
    _entrar_por_enlace(entorno, personas)
    entorno.api.cookies.clear()
    r = entorno.api.post("/api/identidad/sesion", json={"tipo": "telefono", "identificador": TELEFONO, "clave": "258147"})
    assert r.status_code == 401 and r.json()["detail"] == MENSAJE_RECHAZO
