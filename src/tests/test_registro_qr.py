"""QR opaco y revocable del comerciante (#24), sobre la tabla identificador_qr del núcleo (#57).

Corre contra el backend JSON; la tabla y la resolución en PostgreSQL las prueba tests/test_identificador_qr.py.
"""

from __future__ import annotations

import re
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.auditoria import contrato as auditoria
from app.modulos.registro import contrato as registro
from app.modulos.registro import rutas as rutas_registro
from app.nucleo import datos
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Conflicto, Prohibido, ValorInvalido

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

FORMA = re.compile(r"[A-Z2-7]{26}")


def cab(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


@pytest.fixture(autouse=True)
def limites_limpios():
    rutas_registro._RESOLUCION_POR_SESION.limpiar()
    rutas_registro._RESOLUCION_POR_IP.limpiar()
    yield


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def vigente_de_juan(personas) -> str:
    with datos.sesion(personas["comerciante_a"]) as s:
        r = registro.qr_del_comerciante(s)
    assert r["estado"] == "vigente"
    return r["codigo"]


def filas_qr(personas, ids, *, anuladas: bool) -> list[dict]:
    with datos.sesion(personas["comerciante_a"]) as s:
        return s.repo("registro").listar("identificador_qr", filtros={"beneficiario_id": ids.juan}, incluir_anuladas=anuladas)


# ----------------------------------------------------------------------- el código

def test_el_comerciante_ve_su_qr_y_es_solo_un_identificador_sin_significado(personas, ids):
    codigo = vigente_de_juan(personas)
    assert FORMA.fullmatch(codigo)
    with datos.sesion(personas["comerciante_a"]) as s:
        fila = registro._qr_vigentes(s, ids.juan)[0]
    assert codigo not in str(fila), "el código no queda en claro en la fila"


def test_emitir_dos_veces_deja_uno_vigente_y_codigos_distintos(personas, ids):
    primero = vigente_de_juan(personas)
    with datos.sesion(personas["comerciante_a"]) as s:
        segundo = registro.emitir_qr(s, UUID(ids.juan))
        tercero = registro.emitir_qr(s, UUID(ids.juan))
    assert len({primero, segundo, tercero}) == 3
    assert len(filas_qr(personas, ids, anuladas=False)) == 1
    anuladas = [f for f in filas_qr(personas, ids, anuladas=True) if f["anulado_en"]]
    assert len(anuladas) >= 2 and {f["anulado_motivo"] for f in anuladas} == {"reemplazado por uno nuevo"}
    assert vigente_de_juan(personas) == tercero


def test_datos_identicos_no_dan_el_mismo_codigo():
    from app.nucleo import qr

    assert len({qr.nuevo_codigo() for _ in range(200)}) == 200


# --------------------------------------------------------------------- revocación

def test_revocar_deja_rastro_emite_uno_nuevo_y_el_anterior_deja_de_resolver(personas, ids):
    viejo = vigente_de_juan(personas)
    with datos.sesion(personas["comerciante_a"]) as s:
        nuevo = registro.revocar_qr(s, UUID(ids.juan), "perdí el celular (FICTICIO)")
    assert nuevo != viejo and FORMA.fullmatch(nuevo)
    revocada = next(f for f in filas_qr(personas, ids, anuladas=True) if f["anulado_motivo"] == "revocado: perdí el celular (FICTICIO)")
    assert revocada["anulado_en"] and revocada["anulado_por"] == str(personas["comerciante_a"].usuario_id)
    with datos.sesion(personas["entregador_a"]) as s:
        assert registro.resolver_qr(s, viejo) is None
        assert registro.resolver_qr(s, nuevo) == UUID(ids.juan)
    with datos.sesion(personas["admin_a"]) as s:
        acciones = [f["accion"] for f in auditoria.consultar(s) if f["usuario_id"] == str(personas["comerciante_a"].usuario_id)]
    assert "qr.revocar" in acciones and "identificador_qr.anular" in acciones and "identificador_qr.insertar" in acciones


def test_revocar_exige_motivo_y_un_qr_vigente(personas, ids):
    with datos.sesion(personas["comerciante_a"]) as s:
        with pytest.raises(ValorInvalido):
            registro.revocar_qr(s, UUID(ids.juan), "   ")
        for vigente in registro._qr_vigentes(s, ids.juan):
            s.repo("registro").anular("identificador_qr", vigente["id"], "prueba sin vigente (FICTICIO)")
        with pytest.raises(Conflicto):
            registro.revocar_qr(s, UUID(ids.juan), "otra vez (FICTICIO)")
        # Sin vigente y con historial: se informa y no se muestra un QR anterior (CL-4).
        assert registro.qr_del_comerciante(s) == {"beneficiario_id": ids.juan, "codigo": None, "estado": "revocado"}


def test_al_anular_el_registro_su_qr_deja_de_identificarlo_y_se_informa(personas, ids):
    codigo = vigente_de_juan(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("beneficiario", ids.juan, "registro duplicado (FICTICIO)")
    with datos.sesion(personas["comerciante_a"]) as s:
        assert registro.qr_del_comerciante(s) == {"beneficiario_id": ids.juan, "codigo": None, "estado": "revocado"}
    with datos.sesion(personas["entregador_a"]) as s:
        assert registro.resolver_qr(s, codigo) is None  # CL-3


def test_si_falla_la_emision_la_revocacion_no_se_completa(personas, ids, monkeypatch):
    viejo = vigente_de_juan(personas)

    def falla(*_a, **_k):
        raise RuntimeError("falla simulada al emitir")

    monkeypatch.setattr(registro, "_emitir", falla)
    with pytest.raises(RuntimeError), datos.sesion(personas["comerciante_a"]) as s:
        registro.revocar_qr(s, UUID(ids.juan), "prueba de reversión (FICTICIO)")
    monkeypatch.undo()
    assert vigente_de_juan(personas) == viejo  # la transacción se revirtió: sigue vigente (CL-7)


@pytest.mark.parametrize("quien", ["entidad_a", "admin_a", "entregador_a"])
def test_nadie_mas_emite_ni_revoca_ni_ve_el_qr(personas, ids, quien):
    with datos.sesion(personas[quien]) as s:
        with pytest.raises(Prohibido):
            registro.emitir_qr(s, UUID(ids.juan))
        with pytest.raises(Prohibido):
            registro.revocar_qr(s, UUID(ids.juan), "no es mío (FICTICIO)")
        with pytest.raises(Prohibido):
            registro.qr_del_comerciante(s)
        assert s.repo("registro").listar("identificador_qr", incluir_anuladas=True) == []  # CA-8


def test_otro_comerciante_no_alcanza_el_qr_de_juan(personas, ids):
    otro = Claims(uuid4(), UUID(ids.org_a), "comerciante")
    with datos.sesion(otro) as s:
        assert s.repo("registro").listar("identificador_qr", incluir_anuladas=True) == []
        with pytest.raises(Exception):
            registro.emitir_qr(s, UUID(ids.juan))


def test_una_entidad_que_registra_no_emite_el_qr(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        assert registro.emitir_qr_al_registrar(s, UUID(ids.juan)) is None


# ---------------------------------------------------------------------- resolución

def test_solo_el_entregador_autorizado_resuelve_y_lo_demas_da_lo_mismo(personas, ids):
    codigo = vigente_de_juan(personas)
    with datos.sesion(personas["entregador_a"]) as s:
        assert registro.resolver_qr(s, codigo) == UUID(ids.juan)
        assert registro.resolver_qr(s, codigo.lower()) == UUID(ids.juan)
        for otro in ("A" * 26, "", "no-es-un-codigo", codigo[:-1]):
            assert registro.resolver_qr(s, otro) is None
    for quien in ("entidad_a", "admin_a", "comerciante_a", "entregador_b"):
        with datos.sesion(personas[quien]) as s:
            assert registro.resolver_qr(s, codigo) is None, quien


# ---------------------------------------------------------------------------- rutas

def test_la_ruta_del_qr_es_privada_y_sin_cache(api, personas):
    r = api.get("/api/registro/mi-qr", headers=cab(personas["comerciante_a"]))
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert FORMA.fullmatch(r.json()["codigo"])
    assert api.get("/api/registro/mi-qr").status_code == 401
    ajeno = api.get("/api/registro/mi-qr", headers=cab(personas["entidad_a"]))
    assert ajeno.status_code == 200 and ajeno.json() == {"beneficiario_id": None, "codigo": None, "estado": "sin_registro", "svg": None}


def test_revocar_por_la_ruta_exige_sesion_y_motivo(api, personas):
    juan = cab(personas["comerciante_a"])
    antes = api.get("/api/registro/mi-qr", headers=juan).json()["codigo"]
    assert api.post("/api/registro/mi-qr/revocacion", json={"motivo": "perdido (FICTICIO)"}).status_code == 401
    assert api.post("/api/registro/mi-qr/revocacion", headers=juan, json={"motivo": ""}).status_code == 422
    r = api.post("/api/registro/mi-qr/revocacion", headers=juan, json={"motivo": "perdido (FICTICIO)"})
    assert r.status_code == 200 and r.json()["codigo"] != antes
    assert api.get("/api/registro/mi-qr", headers=juan).json()["codigo"] == r.json()["codigo"]


def test_la_resolucion_por_la_ruta_no_trae_datos_y_tiene_limite(api, personas):
    codigo = api.get("/api/registro/mi-qr", headers=cab(personas["comerciante_a"])).json()["codigo"]
    entregador = cab(personas["entregador_a"])
    r = api.post("/api/registro/qr/resolucion", headers=entregador, json={"codigo": codigo})
    assert r.status_code == 200 and r.json() == {"vigente": True} and r.headers["cache-control"] == "no-store"
    assert api.post("/api/registro/qr/resolucion", headers=cab(personas["entidad_a"]), json={"codigo": codigo}).json() == {"vigente": False}
    for _ in range(19):  # con la primera, 20 permitidas; la 21 excede
        assert api.post("/api/registro/qr/resolucion", headers=entregador, json={"codigo": codigo}).status_code == 200
    excedido = api.post("/api/registro/qr/resolucion", headers=entregador, json={"codigo": codigo})
    assert excedido.status_code == 429 and int(excedido.headers["retry-after"]) >= 1
    assert "vigente" not in excedido.text


def test_sin_sesion_la_resolucion_se_limita_por_ip(api):
    for _ in range(5):
        assert api.post("/api/registro/qr/resolucion", json={"codigo": "A" * 26}).status_code == 401
    r = api.post("/api/registro/qr/resolucion", json={"codigo": "A" * 26})
    assert r.status_code == 429 and r.headers["retry-after"]


def test_la_imagen_va_detras_de_una_interfaz_y_genera_svg_real_con_segno(api, personas):
    from app.modulos.registro import imagen_qr

    juan = cab(personas["comerciante_a"])
    respuesta = api.get("/api/registro/mi-qr", headers=juan)
    assert respuesta.status_code == 200 and respuesta.headers["cache-control"] == "no-store"
    cuerpo = respuesta.json()
    svg = cuerpo["svg"]
    assert isinstance(svg, str) and svg.lstrip().startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert "Juan" not in svg and "300" not in svg and "CC" not in svg
    assert len(svg.encode("utf-8")) < 20_000
    # Margen de 4 módulos verificado sobre el objeto segno (CA-9, CL-5).
    import segno

    qr = segno.make(cuerpo["codigo"], error="m", micro=False)
    assert qr.mode == "alphanumeric" and qr.symbol_size(scale=imagen_qr.ESCALA_SVG, border=4)[0] > 0

    vistos: list[str] = []

    def doble(codigo: str) -> str:
        vistos.append(codigo)
        return '<svg xmlns="http://www.w3.org/2000/svg" data-doble="1"></svg>'

    imagen_qr.usar_generador(doble)
    try:
        r = api.get("/api/registro/mi-qr", headers=juan).json()
        assert r["svg"].startswith("<svg") and vistos == [r["codigo"]]
        imagen_qr.usar_generador(lambda c: "<script>no</script>")
        assert api.get("/api/registro/mi-qr", headers=juan).json()["svg"] is None
    finally:
        imagen_qr.usar_generador(None)


def test_vista_web_sin_js_muestra_svg_incrustado_y_permite_revocar(api, personas):
    juan = cab(personas["comerciante_a"])
    assert api.get("/api/registro/web/mi-qr").status_code == 401
    r = api.get("/api/registro/web/mi-qr", headers=juan)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert "<svg" in r.text and "<script" not in r.text.lower()
    assert len(r.content) <= 100 * 1024
    viejo = re.search(r'data-qr-codigo="([A-Z2-7]{26})"', r.text)
    assert viejo is not None
    r_vacio = api.post(
        "/api/registro/web/mi-qr/revocar",
        headers={**juan, "content-type": "application/x-www-form-urlencoded"},
        content="motivo=   ",
    )
    assert r_vacio.status_code == 400 and "motivo" in r_vacio.text.lower()
    r_rev = api.post(
        "/api/registro/web/mi-qr/revocar",
        headers={**juan, "content-type": "application/x-www-form-urlencoded"},
        content="motivo=Perdi+el+celular+FICTICIO",
    )
    assert r_rev.status_code == 200 and r_rev.headers["cache-control"] == "no-store"
    nuevo = re.search(r'data-qr-codigo="([A-Z2-7]{26})"', r_rev.text)
    assert nuevo is not None and nuevo.group(1) != viejo.group(1)
    assert "<svg" in r_rev.text
