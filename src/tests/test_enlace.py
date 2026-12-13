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
from app.nucleo import datos, seudonimo
from app.nucleo import sesion as sesion_nucleo
from app.nucleo.sesion import MENSAJE_ENLACE_INVALIDO, MENSAJE_RECHAZO

from . import test_sesion
from .test_sesion import COMERCIANTE, cookies_puestas

# La API sobre JSON y sobre PostgreSQL: la misma fixture de test_sesion.
entorno = test_sesion.entorno

TELEFONO = "3990000077"
OTRO_TELEFONO = "3990000078"
RUTA_ENLACE = "/api/identidad/enlace"
RUTA_CLAVE = "/api/identidad/clave"


def nuevo_comerciante(personas, telefono: str | None = TELEFONO, nombre: str = "María Nueva (FICTICIO)") -> str:
    """Membresía de comerciante sin cuenta y su beneficiario con el teléfono cifrado,
    como los deja el registro por WhatsApp."""
    usuario = str(uuid.uuid4())
    admin = personas["admin_a"]
    org = str(admin.organizacion_id)
    beneficiario = str(uuid.uuid4())
    documento, version = seudonimo.seudonimo_documento("CC", str(10**9 + uuid.uuid4().int % 10**8))
    contacto = None
    if telefono is not None:
        cuerpo = json.dumps({"nombre": nombre, "telefono": telefono})
        contacto = base64.b64encode(seudonimo.cifrar_campo(
            cuerpo, tabla="beneficiario", campo="contacto_cifrado", id_fila=beneficiario)).decode()
    with datos.sesion(admin) as s:
        s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": usuario, "organizacion_id": org, "rol": "comerciante", "nombre_visible": nombre,
        })
        s.repo("identidad").insertar("beneficiario", {
            "id": beneficiario, "organizacion_id": org, "usuario_id": usuario,
            "seudonimo_documento": base64.b64encode(documento).decode(), "version_llave": version,
            "contacto_cifrado": contacto,
        })
    return usuario


def emitir(personas, usuario: str, quien: str = "entidad_a") -> sesion_nucleo.EnlaceEmitido:
    with datos.sesion(personas[quien]) as s:
        return contrato.emitir_enlace_de_acceso(s, usuario_id=uuid.UUID(usuario))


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
            contrato.emitir_enlace_de_acceso(s, usuario_id=uuid.UUID(usuario))


def test_no_se_emite_para_quien_no_es_comerciante_ni_para_quien_ya_tiene_clave(entorno, personas):
    analista = str(personas["entidad_a"].usuario_id)
    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):
        emitir(personas, analista)
    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):
        emitir(personas, COMERCIANTE)  # Juan ya tiene clave


def test_el_telefono_de_otra_cuenta_no_se_reutiliza(entorno, personas):
    usuario = nuevo_comerciante(personas, telefono="3990000001")  # el de Juan
    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):
        emitir(personas, usuario)


def test_quien_emite_no_escoge_el_telefono(entorno, personas):
    """Revisión de seguridad, hallazgo 1: el enlace queda atado al teléfono del registro."""
    import inspect

    assert "telefono" not in inspect.signature(contrato.emitir_enlace_de_acceso).parameters
    usuario = nuevo_comerciante(personas, telefono=OTRO_TELEFONO)
    enlace = emitir(personas, usuario)
    assert enlace.telefono == OTRO_TELEFONO and OTRO_TELEFONO not in repr(enlace)
    assert usar(entorno.api, enlace.valor).status_code == 200
    # La cuenta creada es la de ese teléfono: con él y la clave nueva se entra.
    csrf = entorno.api.get("/api/identidad/sesion").json()["csrf"]
    assert entorno.api.post(RUTA_CLAVE, json={"clave": "258147"}, headers={"x-csrf-token": csrf}).status_code == 204
    entorno.api.cookies.clear()
    r = entorno.api.post("/api/identidad/sesion", json={"tipo": "telefono", "identificador": OTRO_TELEFONO, "clave": "258147"})
    assert r.status_code == 200 and r.json()["usuario_id"] == usuario


@pytest.mark.parametrize("telefono", [None, "no-es-un-telefono"])
def test_sin_telefono_valido_en_el_registro_no_se_emite(entorno, personas, telefono):
    usuario = nuevo_comerciante(personas, telefono=telefono)
    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):
        emitir(personas, usuario)


def test_los_modulos_no_tocan_cuentas_ni_enlaces_directamente():
    """Solo nucleo.sesion usa s.acceso(): un módulo no puede emitir con un teléfono propio."""
    import re

    from .conftest import SRC

    hallazgos = [str(a.relative_to(SRC)) for a in (SRC / "app" / "modulos").rglob("*.py")
                 if re.search(r"\.acceso\s*\(", a.read_text(encoding="utf-8"))]
    assert hallazgos == []


def test_dos_emisiones_simultaneas_dejan_un_solo_enlace_vivo(entorno, personas):
    """Revisión de seguridad, hallazgo 2: la primera emisión sigue abierta mientras llega la
    segunda. Antes quedaban vivos los dos; ahora la segunda espera y anula la primera."""
    import threading
    import time

    usuario = nuevo_comerciante(personas)
    abierta, resultado = threading.Event(), {}

    def primera():
        with datos.sesion(personas["entidad_a"]) as s:
            resultado["uno"] = contrato.emitir_enlace_de_acceso(s, usuario_id=uuid.UUID(usuario))
            abierta.set()
            time.sleep(0.8)

    def segunda():
        abierta.wait(5)
        resultado["dos"] = emitir(personas, usuario)

    hilos = [threading.Thread(target=primera), threading.Thread(target=segunda)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(15)
    assert usar(entorno.api, resultado["uno"].valor).status_code == 401
    assert usar(entorno.api, resultado["dos"].valor).status_code == 200


def test_si_deja_de_ser_comerciante_el_enlace_no_sirve(entorno, personas):
    """Revisión de seguridad, hallazgo 4: se vuelve a exigir la membresía de comerciante al usarlo."""
    usuario = nuevo_comerciante(personas)
    enlace = emitir(personas, usuario)
    with datos.sesion(personas["admin_a"]) as s:
        repo = s.repo("identidad")
        m = repo.listar("usuario_organizacion", filtros={"usuario_id": usuario})[0]
        repo.anular("usuario_organizacion", m["id"], "pasa a operador")
        repo.insertar("usuario_organizacion", {
            "usuario_id": usuario, "organizacion_id": m["organizacion_id"], "rol": "entidad",
            "nombre_visible": m["nombre_visible"],
        })
    assert usar(entorno.api, enlace.valor).status_code == 401


def test_varias_peticiones_de_clave_de_la_misma_sesion_no_calculan_en_paralelo():
    """Revisión de seguridad, hallazgo 5."""
    with sesion_nucleo._una_clave_por_sesion("s1"):
        with pytest.raises(sesion_nucleo.ClaveEnCurso):
            with sesion_nucleo._una_clave_por_sesion("s1"):
                pass
        with sesion_nucleo._una_clave_por_sesion("s2"):
            pass
    with sesion_nucleo._una_clave_por_sesion("s1"):
        pass


@pytest.mark.parametrize("ruta", [RUTA_ENLACE, "/api/identidad/sesion"])
def test_desde_un_origen_no_autorizado_no_se_entra(entorno, personas, ruta):
    """Revisión de seguridad, hallazgo 6: otro subdominio del mismo sitio no sirve."""
    enlace = emitir(personas, nuevo_comerciante(personas))
    cuerpo = {"enlace": enlace.valor} if ruta == RUTA_ENLACE else \
        {"tipo": "telefono", "identificador": "3990000001", "clave": "246813"}
    for origen in ("https://otro.arkoiot.com", "null"):
        r = entorno.api.post(ruta, json=cuerpo, headers={"origin": origen, "sec-fetch-site": "same-site"})
        assert r.status_code == 403
    r = entorno.api.post(ruta, json=cuerpo, headers={"origin": "http://localhost:5173"})
    assert r.status_code == 200


# ------------------------------------------------------- crear la clave (CL-9)

def _entrar_por_enlace(entorno, personas, telefono: str = TELEFONO) -> tuple[str, str]:
    usuario = nuevo_comerciante(personas, telefono=telefono)
    r = usar(entorno.api, emitir(personas, usuario).valor)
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


# ----------------------------------------------- registro ciudadano tomado por una entidad

def test_una_entidad_que_toma_un_registro_ciudadano_puede_emitirle_el_enlace_al_comerciante(entorno, personas, ids):
    """Tomar un registro ciudadano pasa la cuenta del comerciante a la entidad (issue #12).

    El enlace exige una membresía vigente de comerciante en la organización de quien lo emite y el
    beneficiario, con el teléfono, visible para esa entidad. Antes de tomar no se cumple ninguna; al
    tomar, la membresía del registro ciudadano se anula y se crea una en la entidad.
    """
    from app.modulos.registro import contrato as registro
    from app.nucleo.claims import Claims

    usuario = uuid.uuid4()
    entidad = personas["entidad_a"]
    with datos.sesion(Claims(usuario, personas["comerciante_a"].organizacion_id, "comerciante")) as s:
        creado = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento=str(10**9 + uuid.uuid4().int % 10**8),
            contacto={"nombre": "Rosa Ciudadana (FICTICIO)", "telefono": TELEFONO},
            negocio={"nombre": "Local ciudadano (FICTICIO)"}, acepta_tratamiento=True, canal="chat")
    assert creado["organizacion_id"] == ids.org_ciudadana

    with pytest.raises(sesion_nucleo.EnlaceNoEmitido):  # ni lo ve ni es suyo
        emitir(personas, str(usuario))

    with datos.sesion(entidad) as s:
        contrato.tomar_registro(s, uuid.UUID(creado["beneficiario_id"]), "Figura en el censo de afectados (FICTICIO)")
    with datos.sesion(entidad) as s:  # sin repetir la toma: la membresía ya es de la entidad
        vigentes = [m for m in s.repo("identidad").listar("usuario_organizacion") if m["usuario_id"] == str(usuario)]
        assert [(m["rol"], m["organizacion_id"]) for m in vigentes] == [("comerciante", ids.org_a)]

    enlace = emitir(personas, str(usuario))  # sin EnlaceNoEmitido
    assert enlace.telefono == TELEFONO and enlace.valor

    r = usar(entorno.api, enlace.valor)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["usuario_id"], cuerpo["rol"], cuerpo["organizacion_id"]) == (str(usuario), "comerciante", ids.org_a)
    assert cuerpo["debe_crear_clave"] is True
    # El registro del registro ciudadano quedó donde estaba y la membresía anulada dice quién y por qué.
    with datos.sesion(Claims(usuario, uuid.UUID(ids.org_a), "comerciante")) as s:
        todas = s.repo("identidad").listar("usuario_organizacion", filtros={"usuario_id": str(usuario)}, incluir_anuladas=True)
        vieja = next(m for m in todas if m["organizacion_id"] == ids.org_ciudadana)
        assert vieja["anulado_por"] == str(entidad.usuario_id)
        assert vieja["anulado_motivo"] == "tomado por Alcaldía Ficticia de Cali (FICTICIO)"
        assert len(todas) == 2
