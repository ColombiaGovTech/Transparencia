"""Escaneo de QR, estados de la entrega y confirmación con el beneficiario presente (#19).

Las pruebas del contrato corren en los dos backends (JSON y PostgreSQL desechable); las que
cruzan organizaciones (Mis apoyos) y las de las rutas, solo con JSON. Todos los datos son los de
la semilla ficticia. Mapa de la jornada 2 de la Alcaldía (ver docs/desarrollo/contratos.md):
z1-07 en camino de Entregador Tres, z1-06 reportada y z1-08 asignada de Entregador Dos,
z1-01 confirmada, z1-10 observada de Tres y z1-09 programada.

La confirmación acepta solo el QR opaco de `registro` (#106): los códigos de estas pruebas salen de
`ayuda_qr`, y el código de la lógica simulada de `identidad` ("QRS-...") cuenta como desconocido.
"""

from __future__ import annotations

import json
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.auditoria import contrato as auditoria
from app.modulos.entregas import contrato as entregas
from app.modulos.identidad import contrato as identidad
from app.modulos.puntaje import contrato as puntaje
from app.modulos.registro import contrato as registro
from app.nucleo import datos, eventos, simulacion
from app.nucleo.claims import Claims
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, ValorInvalido

from .ayuda_qr import qr_real as qr_de
from .ayuda_qr import revocar_qr_real

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

AJENO = "Este QR no corresponde a esta entrega."
CONFIRMADA = "Esta entrega ya fue confirmada."
ALCALDIA = "Alcaldía Ficticia de Cali (FICTICIO)"
RECHAZO = "entrega.escaneo_rechazado"


@pytest.fixture(params=["json", pytest.param("postgres", marks=pytest.mark.postgres)])
def backend(request):
    """El almacén activo: archivos JSON o una base PostgreSQL desechable con RLS real."""
    if request.param == "postgres":
        datos.reiniciar(AlmacenPostgres(pool=request.getfixturevalue("base_pg").pool))
    return request.param


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def cab(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


# ------------------------------------------------------------------- ayudas

def qr_simulado_de(personas, beneficiario_id: str) -> str:
    """El código "QRS-..." que la lógica simulada de `identidad` da por válido (ya no confirma nada)."""
    with datos.sesion(personas["entidad_a"]) as s:
        return identidad.qr_vigente(s, UUID(beneficiario_id))


def fila_de(personas, entrega_id: str) -> dict:
    with datos.sesion(personas["entidad_a"]) as s:
        return next(f for f in entregas.listar_entregas(s, incluir_anuladas=True) if f["id"] == str(entrega_id))


def historial_de(personas, entrega_id: str) -> list[dict]:
    with datos.sesion(personas["entidad_a"]) as s:
        return entregas.historial_de_entrega(s, UUID(str(entrega_id)))


def auditoria_de(personas, entrega_id: str) -> list[dict]:
    with datos.sesion(personas["admin_a"]) as s:
        return [f for f in auditoria.consultar(s) if f["entidad_id"] == str(entrega_id)]


def probabilidad(personas, ids, persona: str, programa: str = "a", tipo: str = "kit de recuperación") -> float:
    with datos.sesion(personas["entidad_a"]) as s:
        return puntaje.puntaje_de(s, UUID(ids.b(persona)), tipo, UUID(ids.programa(programa)))["probabilidad"]


def apoyo_de(personas, entrega_id) -> tuple[str, str]:
    """(tipo de apoyo, programa) de la jornada de una entrega."""
    jornada_id = fila_de(personas, entrega_id)["jornada_id"]
    with datos.sesion(personas["entidad_a"]) as s:
        programa_id = entregas.obtener_jornada(s, UUID(jornada_id))["programa_id"]
        return entregas.obtener_programa(s, UUID(programa_id))["tipo_apoyo"], programa_id


def total_confirmadas(personas) -> int:
    return sum(z["entregas"] for z in confirmadas_por_zona(personas).values())


def confirmadas_por_zona(personas) -> dict:
    with datos.sesion(personas["entidad_a"]) as s:
        return entregas.conteos_confirmadas_por_zona(s)


def capturar() -> list:
    visto: list = []
    eventos.suscribir(eventos.EntregaCambioEstado, lambda e, s: visto.append((e.estado_anterior, e.estado_nuevo)))
    return visto


def en_camino(ids) -> UUID:
    """z1-07, de Entregador Tres."""
    return UUID(ids.entrega("a2", "z1-07"))


# ------------------------------------------------- CA-1, CA-2, CA-11: el avance

def test_ca1_ca2_el_entregador_inicia_la_ruta_y_reporta_sin_verificar(backend, personas, ids):
    visto = capturar()
    entrega = UUID(ids.entrega("a2", "z1-08"))  # asignada a Dos
    antes = confirmadas_por_zona(personas)
    with datos.sesion(personas["entregador_a2"]) as s:
        assert entregas.cambiar_estado(s, entrega, "en_camino")["estado"] == "en_camino"
        assert entregas.cambiar_estado(s, entrega, "reportada")["estado"] == "reportada"
    assert [(h["estado_anterior"], h["estado_nuevo"]) for h in historial_de(personas, entrega)] == [
        ("asignada", "en_camino"), ("en_camino", "reportada")]
    assert visto == [("asignada", "en_camino"), ("en_camino", "reportada")]
    assert fila_de(personas, entrega)["estado"] == "reportada"  # la entidad la ve
    with datos.sesion(personas["entregador_a2"]) as s:  # y el entregador
        assert str(entrega) in {f["id"] for f in entregas.listar_entregas(s)}
    assert confirmadas_por_zona(personas) == antes, "reportada no cuenta como verificada"


@pytest.mark.parametrize("quien,persona,estado", [
    ("entidad_a", "z1-09", "reportada"),  # programada no salta a reportada
    ("entregador_a2", "z1-08", "reportada"),  # asignada no salta a reportada
    ("entidad_a", "z1-01", "en_camino"),  # confirmada no retrocede
])
def test_ca11_una_transicion_fuera_del_diagrama_se_rechaza_y_el_estado_no_cambia(backend, personas, ids, quien, persona, estado):
    entrega = ids.entrega("a2", persona)
    antes = fila_de(personas, entrega)["estado"]
    with pytest.raises(Conflicto):
        with datos.sesion(personas[quien]) as s:
            entregas.cambiar_estado(s, UUID(entrega), estado)
    assert fila_de(personas, entrega)["estado"] == antes
    assert historial_de(personas, entrega) == []


def test_ca8_repetir_cambiar_estado_con_la_misma_clave_devuelve_la_primera_respuesta(backend, personas, ids):
    visto = capturar()
    entrega = UUID(ids.entrega("a2", "z1-08"))
    with datos.sesion(personas["entregador_a2"]) as s:
        primera = entregas.cambiar_estado(s, entrega, "en_camino", clave_idempotencia="k-1")
        entregas.cambiar_estado(s, entrega, "reportada")  # la entrega ya siguió su camino
        repetida = entregas.cambiar_estado(s, entrega, "en_camino", clave_idempotencia="k-1")
    assert repetida == primera and repetida["estado"] == "en_camino"
    assert len(historial_de(personas, entrega)) == 2, "la repetición no agrega un evento"
    assert visto == [("asignada", "en_camino"), ("en_camino", "reportada")]


def test_ca8_una_peticion_que_falla_no_consume_la_clave_y_otra_persona_no_la_hereda(backend, personas, ids):
    entrega = UUID(ids.entrega("a2", "z1-08"))
    with datos.sesion(personas["entregador_a2"]) as s:
        with pytest.raises(Conflicto):
            entregas.cambiar_estado(s, entrega, "reportada", clave_idempotencia="k-2")  # asignada no salta
        assert entregas.cambiar_estado(s, entrega, "en_camino", clave_idempotencia="k-2")["estado"] == "en_camino"
    with datos.sesion(personas["entidad_a"]) as s, pytest.raises(Conflicto):  # otra persona, misma clave: no recibe el resultado ajeno
        entregas.cambiar_estado(s, entrega, "observada", clave_idempotencia="k-2")  # en camino no pasa a observada


# ------------------------------------------------------ CA-3: escanear sin confirmar

@pytest.mark.parametrize("persona,quien", [("z1-07", "entregador_a3"), ("z1-06", "entregador_a2")])
def test_ca3_el_escaneo_valido_muestra_negocio_apoyo_y_entidad_y_nada_mas(backend, personas, ids, persona, quien):
    entrega = ids.entrega("a2", persona)
    qr = qr_de(personas, ids.b(persona))
    with datos.sesion(personas["entidad_a"]) as s:
        negocios = {n["nombre"] for n in registro.listar_negocios(s, UUID(ids.b(persona)))}
        apoyo = entregas.obtener_programa(s, UUID(ids.programa("a")))["tipo_apoyo"]
    antes = fila_de(personas, entrega)
    with datos.sesion(personas[quien]) as s:
        vista = entregas.escanear_qr(s, UUID(entrega), qr)
    assert set(vista) == {"negocio", "apoyo", "entidad"}
    assert set(vista["negocio"].split("; ")) <= negocios and vista["negocio"] != "sin dato"
    assert (vista["apoyo"], vista["entidad"]) == (apoyo, ALCALDIA)
    assert qr not in json.dumps(vista), "no se devuelve el código (CA-16)"
    assert fila_de(personas, entrega) == antes, "escanear no confirma ni cambia nada"
    assert historial_de(personas, entrega) == []


def test_el_escaneo_valido_no_deja_el_codigo_en_ninguna_parte(backend, personas, ids):
    entrega = en_camino(ids)
    qr = qr_de(personas, ids.b("z1-07"))
    with datos.sesion(personas["entregador_a3"]) as s:
        entregas.escanear_qr(s, entrega, qr)
        entregas.confirmar_con_qr(s, entrega, qr, clave_idempotencia="k-qr")
    huellas = json.dumps(auditoria_de(personas, entrega)) + json.dumps(historial_de(personas, entrega))
    assert qr not in huellas and qr not in str(simulacion.claves_idempotencia)  # CA-16


# ----------------------------------------------- CA-4, CA-9, CA-18: confirmar

def test_ca4_ca9_ca18_confirmar_registra_beneficiario_entrega_entregador_hora_y_sube_el_puntaje(backend, personas, ids):
    visto = capturar()
    entrega = en_camino(ids)
    qr = qr_de(personas, ids.b("z1-07"))
    antes = probabilidad(personas, ids, "z1-07")
    antes_conf = confirmadas_por_zona(personas)
    with datos.sesion(personas["entregador_a3"]) as s:
        escaneo = entregas.escanear_qr(s, entrega, qr)
        assert escaneo["entidad"] == ALCALDIA
        confirmada = entregas.confirmar_con_qr(s, entrega, qr, aceptacion_beneficiario=True)
    assert confirmada["estado"] == "confirmada"
    [evento] = historial_de(personas, entrega)
    assert (evento["estado_anterior"], evento["estado_nuevo"], evento["via"]) == ("en_camino", "confirmada", "qr")
    assert evento["beneficiario_id"] == ids.b("z1-07") and evento["entregador_id"] == ids.entregador_de("a3")
    assert evento["usuario_id"] == str(personas["entregador_a3"].usuario_id) and evento["ocurrido_en"]
    asiento = next(f for f in auditoria_de(personas, entrega) if f["accion"] == "entrega.confirmar")
    assert asiento["detalle"]["beneficiario_id"] == ids.b("z1-07") and asiento["detalle"]["entregador_id"] == ids.entregador_de("a3")
    assert asiento["usuario_id"] == str(personas["entregador_a3"].usuario_id) and asiento["ocurrido_en"]
    assert visto == [("en_camino", "confirmada")]
    assert antes == 0.0 and probabilidad(personas, ids, "z1-07") == pytest.approx(0.95)  # CA-9
    assert total_confirmadas(personas) == sum(z["entregas"] for z in antes_conf.values()) + 1


def test_ca4_si_el_beneficiario_no_acepta_la_entrega_no_pasa_a_confirmada(backend, personas, ids):
    entrega = en_camino(ids)
    qr = qr_de(personas, ids.b("z1-07"))
    antes = confirmadas_por_zona(personas)
    with datos.sesion(personas["entregador_a3"]) as s:
        fila = entregas.confirmar_con_qr(s, entrega, qr, aceptacion_beneficiario=False)
    assert fila["estado"] == "observada"
    assert historial_de(personas, entrega)[-1]["origen"] == "el beneficiario no aceptó"
    assert confirmadas_por_zona(personas) == antes
    assert probabilidad(personas, ids, "z1-07") == 0.0


def test_ca18_cada_cambio_de_estado_queda_en_la_auditoria_con_usuario_fecha_y_hora(backend, personas, ids):
    entrega = UUID(ids.entrega("a2", "z1-08"))
    with datos.sesion(personas["entregador_a2"]) as s:
        entregas.cambiar_estado(s, entrega, "en_camino")
        entregas.cambiar_estado(s, entrega, "reportada")
    cambios = [f for f in auditoria_de(personas, entrega) if f["accion"] == "entrega.estado"]
    assert [(f["detalle"]["de"], f["detalle"]["a"]) for f in cambios] == [("asignada", "en_camino"), ("en_camino", "reportada")]
    assert {f["usuario_id"] for f in cambios} == {str(personas["entregador_a2"].usuario_id)} and all(f["ocurrido_en"] for f in cambios)


# ------------------------------------------------- CA-5, CA-6, CA-7, CL-3, CL-6

def test_ca5_un_qr_ajeno_o_desconocido_se_rechaza_con_el_mismo_texto_y_la_entrega_no_cambia(backend, personas, ids):
    entrega = en_camino(ids)
    ajeno = qr_de(personas, ids.b("z1-08"))
    antes = fila_de(personas, entrega)
    for codigo in (ajeno, "QRS-INVENTADO", "", "otra-cosa"):
        with datos.sesion(personas["entregador_a3"]) as s, pytest.raises(Conflicto) as e1:
            entregas.escanear_qr(s, entrega, codigo)
        with datos.sesion(personas["entregador_a3"]) as s, pytest.raises(Conflicto) as e2:
            entregas.confirmar_con_qr(s, entrega, codigo)
        assert str(e1.value) == str(e2.value) == AJENO
    assert fila_de(personas, entrega) == antes and historial_de(personas, entrega) == []


def test_ca2_un_qr_revocado_no_confirma_y_el_vigente_si(backend, personas, ids):
    entrega = en_camino(ids)
    viejo = qr_de(personas, ids.b("z1-07"))
    nuevo = revocar_qr_real(personas, ids.b("z1-07"))
    assert nuevo != viejo
    for operacion in (entregas.escanear_qr, entregas.confirmar_con_qr):
        with datos.sesion(personas["entregador_a3"]) as s, pytest.raises(Conflicto) as e:
            operacion(s, entrega, viejo)
        assert str(e.value) == AJENO, "el real no distingue un revocado de uno desconocido"
    assert fila_de(personas, entrega)["estado"] == "en_camino"
    with datos.sesion(personas["entregador_a3"]) as s:
        assert entregas.confirmar_con_qr(s, entrega, nuevo)["estado"] == "confirmada"


def test_106_ca1_un_qrs_valido_segun_la_logica_simulada_se_rechaza_como_uno_desconocido(backend, personas, ids):
    entrega = en_camino(ids)
    simulado = qr_simulado_de(personas, ids.b("z1-07"))
    assert simulado.startswith("QRS-")
    with datos.sesion(personas["entregador_a3"]) as s:
        assert identidad.resolver_qr(s, simulado) == UUID(ids.b("z1-07")), "la lógica simulada lo da por bueno"
    antes = fila_de(personas, entrega)
    textos = []
    for codigo in (simulado, "QRS-INVENTADO"):
        for operacion in (entregas.escanear_qr, entregas.confirmar_con_qr):
            with datos.sesion(personas["entregador_a3"]) as s, pytest.raises(Conflicto) as e:
                operacion(s, entrega, codigo)
            textos.append(str(e.value))
    assert set(textos) == {AJENO}
    assert fila_de(personas, entrega) == antes and historial_de(personas, entrega) == []
    # CA-4: el rechazo queda en la auditoría, con el mismo motivo que un código desconocido y sin el código.
    rechazos = [f for f in auditoria_de(personas, entrega) if f["accion"] == RECHAZO]
    assert [f["detalle"]["motivo"] for f in rechazos] == ["qr_desconocido"] * 4
    assert simulado not in json.dumps(rechazos)
    # CA-2: el QR opaco vigente del beneficiario correcto sí confirma.
    with datos.sesion(personas["entregador_a3"]) as s:
        assert entregas.confirmar_con_qr(s, entrega, qr_de(personas, ids.b("z1-07")))["estado"] == "confirmada"


def test_ca7_una_entrega_confirmada_no_se_confirma_otra_vez_ni_cambia_el_puntaje(backend, personas, ids):
    visto = capturar()
    entrega = en_camino(ids)
    qr = qr_de(personas, ids.b("z1-07"))
    with datos.sesion(personas["entregador_a3"]) as s:
        entregas.confirmar_con_qr(s, entrega, qr, clave_idempotencia="k-a")
    puntaje_antes, eventos_antes = probabilidad(personas, ids, "z1-07"), len(historial_de(personas, entrega))
    for clave in ("k-b", None):  # una petición nueva, con otra clave o sin ella
        for operacion in (entregas.escanear_qr, entregas.confirmar_con_qr):
            with datos.sesion(personas["entregador_a3"]) as s, pytest.raises(Conflicto) as e:
                operacion(s, entrega, qr) if operacion is entregas.escanear_qr else operacion(s, entrega, qr, clave_idempotencia=clave)
            assert str(e.value) == CONFIRMADA
    assert len(historial_de(personas, entrega)) == eventos_antes
    assert probabilidad(personas, ids, "z1-07") == puntaje_antes
    assert visto == [("en_camino", "confirmada")]


@pytest.mark.parametrize("persona,quien,estado", [
    ("z1-08", "entregador_a2", "Asignada"),
    ("z1-10", "entregador_a3", "Observada"),
])
def test_cl3_escanear_una_entrega_que_no_va_en_camino_ni_reportada_nombra_su_estado(backend, personas, ids, persona, quien, estado):
    qr = qr_de(personas, ids.b(persona))
    with datos.sesion(personas[quien]) as s, pytest.raises(Conflicto) as e:
        entregas.escanear_qr(s, UUID(ids.entrega("a2", persona)), qr)
    assert str(e.value) == f"Esta entrega está en estado {estado} y no se puede escanear."
    with datos.sesion(personas["entidad_a"]) as s, pytest.raises(Conflicto) as e:
        entregas.escanear_qr(s, UUID(ids.entrega("a2", "z1-09")), qr_de(personas, ids.b("z1-09")))
    assert str(e.value) == "Esta entrega está en estado Programada y no se puede escanear."


def test_cl6_el_rechazo_queda_en_la_auditoria_aunque_la_transaccion_se_revierta(backend, personas, ids):
    entrega = en_camino(ids)
    ajeno = qr_de(personas, ids.b("z1-08"))
    revocado = qr_de(personas, ids.b("z1-07"))
    revocar_qr_real(personas, ids.b("z1-07"))
    for codigo in (ajeno, "QRS-INVENTADO", revocado):
        with pytest.raises(Exception):  # noqa: B017 - la transacción de la petición se revierte con el error
            with datos.sesion(personas["entregador_a3"]) as s:
                entregas.confirmar_con_qr(s, entrega, codigo)
    rechazos = [f for f in auditoria_de(personas, entrega) if f["accion"] == RECHAZO]
    assert [f["detalle"]["motivo"] for f in rechazos] == ["qr_ajeno", "qr_desconocido", "qr_desconocido"]
    assert {f["usuario_id"] for f in rechazos} == {str(personas["entregador_a3"].usuario_id)}
    texto = json.dumps(rechazos)
    assert not any(c and c in texto for c in (ajeno, revocado, "QRS-INVENTADO")), "ni el código ni datos personales"
    assert all(set(f["detalle"]) == {"motivo", "estado", "via"} for f in rechazos)


def test_cl6_tambien_se_audita_la_entrega_ya_confirmada_y_el_estado_que_no_se_escanea(backend, personas, ids):
    entrega = en_camino(ids)
    qr = qr_de(personas, ids.b("z1-07"))
    with datos.sesion(personas["entregador_a3"]) as s:
        entregas.confirmar_con_qr(s, entrega, qr)
    with pytest.raises(Conflicto):
        with datos.sesion(personas["entregador_a3"]) as s:
            entregas.confirmar_con_qr(s, entrega, qr)
    asignada = ids.entrega("a2", "z1-08")
    with pytest.raises(Conflicto):
        with datos.sesion(personas["entregador_a2"]) as s:
            entregas.escanear_qr(s, UUID(asignada), qr_de(personas, ids.b("z1-08")))
    assert [f["detalle"]["motivo"] for f in auditoria_de(personas, entrega) if f["accion"] == RECHAZO] == ["ya_confirmada"]
    assert [f["detalle"]["motivo"] for f in auditoria_de(personas, asignada) if f["accion"] == RECHAZO] == ["estado_no_escaneable"]


# ----------------------------------------------- CA-8, CA-10, CA-15, CA-12, CA-21

def test_ca8_repetir_la_confirmacion_con_la_misma_clave_no_agrega_un_segundo_evento(backend, personas, ids):
    visto = capturar()
    entrega = en_camino(ids)
    qr = qr_de(personas, ids.b("z1-07"))
    with datos.sesion(personas["entregador_a3"]) as s:
        primera = entregas.confirmar_con_qr(s, entrega, qr, clave_idempotencia="k-conf")
        assert entregas.confirmar_con_qr(s, entrega, qr, clave_idempotencia="k-conf") == primera
    assert len(historial_de(personas, entrega)) == 1 and visto == [("en_camino", "confirmada")]


def test_ca10_ninguna_via_lleva_a_confirmada_sin_un_qr_valido(backend, personas, ids):
    entrega = en_camino(ids)
    for quien in ("entregador_a3", "entidad_a", "admin_a"):
        with datos.sesion(personas[quien]) as s, pytest.raises(Prohibido):
            entregas.cambiar_estado(s, entrega, "confirmada")
    with datos.sesion(personas["entregador_a3"]) as s:  # el procedimiento alternativo tampoco confirma
        assert entregas.confirmar_sin_qr(s, entrega, motivo="sin_qr", nota="No tiene el código.")["estado"] == "reportada"
    assert "confirmada" not in {h["estado_nuevo"] for h in historial_de(personas, entrega)}
    assert fila_de(personas, entrega)["estado"] == "reportada"


def test_ca15_un_entregador_no_ve_ni_escanea_ni_confirma_ni_mueve_entregas_ajenas(backend, personas, ids):
    entrega = en_camino(ids)  # es de Tres
    qr = qr_de(personas, ids.b("z1-07"))
    with datos.sesion(personas["entregador_a2"]) as s:
        assert str(entrega) not in {f["id"] for f in entregas.listar_entregas(s)}
        for operacion in (
            lambda: entregas.escanear_qr(s, entrega, qr),
            lambda: entregas.confirmar_con_qr(s, entrega, qr),
            lambda: entregas.cambiar_estado(s, entrega, "reportada"),
            lambda: entregas.confirmar_sin_qr(s, entrega, motivo="sin_qr", nota="x"),
        ):
            with pytest.raises(NoEncontrado):
                operacion()
    assert fila_de(personas, entrega)["estado"] == "en_camino"


def test_ca12_el_historial_tiene_un_evento_por_transicion_con_fecha_hora_y_autor_sin_sobrescribir(backend, personas, ids):
    entrega = UUID(ids.entrega("a2", "z1-08"))
    qr = qr_de(personas, ids.b("z1-08"))
    with datos.sesion(personas["entregador_a2"]) as s:
        entregas.cambiar_estado(s, entrega, "en_camino")
    primero = historial_de(personas, entrega)
    with datos.sesion(personas["entregador_a2"]) as s:
        entregas.confirmar_con_qr(s, entrega, qr)
    with datos.sesion(personas["entidad_a"]) as s:
        entregas.cambiar_estado(s, entrega, "observada")
    final = historial_de(personas, entrega)
    assert [(h["estado_anterior"], h["estado_nuevo"]) for h in final] == [
        ("asignada", "en_camino"), ("en_camino", "confirmada"), ("confirmada", "observada")]
    assert final[0] == primero[0], "un evento ya escrito no se sobrescribe"
    assert [h["rol"] for h in final] == ["entregador", "entregador", "entidad"]
    assert all(h["ocurrido_en"] and h["usuario_id"] for h in final)


def test_ca21_el_aviso_lleva_solo_identificadores_opacos_y_un_rechazo_no_emite_ninguno(backend, personas, ids):
    avisos: list = []
    eventos.suscribir(eventos.EntregaCambioEstado, lambda e, s: avisos.append(e))
    entrega = en_camino(ids)
    with pytest.raises(Conflicto):
        with datos.sesion(personas["entregador_a3"]) as s:
            entregas.confirmar_con_qr(s, entrega, "QRS-INVENTADO")
    assert avisos == [], "una confirmación rechazada no avisa nada"
    with datos.sesion(personas["entregador_a3"]) as s:
        entregas.confirmar_con_qr(s, entrega, qr_de(personas, ids.b("z1-07")))
    [aviso] = avisos
    assert set(type(aviso).__dataclass_fields__) == {"ocurrido_en", "entrega_id", "organizacion_id", "estado_anterior", "estado_nuevo"}
    assert (str(aviso.entrega_id), aviso.estado_nuevo) == (str(entrega), "confirmada") and aviso.ocurrido_en


# ------------------------------------------------------- CA-14: sin QR

def test_ca14_el_procedimiento_alternativo_deja_la_entrega_reportada_en_revision_sin_verificar(backend, personas, ids):
    visto = capturar()
    entrega = en_camino(ids)
    antes = confirmadas_por_zona(personas)
    with datos.sesion(personas["entregador_a3"]) as s:
        fila = entregas.confirmar_sin_qr(s, entrega, motivo="qr_ilegible", nota="  El QR está  borroso. ", clave_idempotencia="k-alt")
        assert entregas.confirmar_sin_qr(s, entrega, motivo="qr_ilegible", nota="otra", clave_idempotencia="k-alt") == fila
    assert fila["estado"] == "reportada"  # 107 CA-1: reportada, no observada
    [evento] = historial_de(personas, entrega)
    assert (evento["estado_anterior"], evento["estado_nuevo"]) == ("en_camino", "reportada")
    assert (evento["origen"], evento["motivo"], evento["nota"]) == ("confirmación alternativa", "qr_ilegible", "El QR está borroso.")
    assert visto == [("en_camino", "reportada")]
    assert confirmadas_por_zona(personas) == antes, "no figura como confirmada ni verificada"
    assert probabilidad(personas, ids, "z1-07") == pytest.approx(0.60), "reportada pesa medio, no alto"
    detalle = next(f for f in auditoria_de(personas, entrega) if f["accion"] == "entrega.confirmacion_alternativa")["detalle"]
    assert detalle["origen"] == "confirmación alternativa" and detalle["de"] == "en_camino" and "nota" not in detalle


def test_ca14_desde_reportada_conserva_el_estado_y_agrega_el_reporte_al_historial(backend, personas, ids):
    visto = capturar()
    entrega = UUID(ids.entrega("a2", "z1-06"))  # reportada, de Dos
    with datos.sesion(personas["entregador_a2"]) as s:
        assert entregas.confirmar_sin_qr(s, entrega, motivo="sin_telefono", nota="No tiene celular.")["estado"] == "reportada"
    [evento] = historial_de(personas, entrega)
    assert (evento["estado_anterior"], evento["estado_nuevo"]) == ("reportada", "reportada")
    assert (evento["origen"], evento["motivo"], evento["nota"]) == ("confirmación alternativa", "sin_telefono", "No tiene celular.")
    assert visto == [], "el estado no cambió: ningún aviso"


def test_107_ca2_ca3_la_entrega_reportada_sin_qr_la_confirma_despues_el_qr_de_la_persona(backend, personas, ids):
    entrega, otra = en_camino(ids), UUID(ids.entrega("a2", "z1-08"))
    qr, ajeno = qr_de(personas, ids.b("z1-07")), qr_de(personas, ids.b("z1-08"))
    antes = confirmadas_por_zona(personas)
    with datos.sesion(personas["entregador_a3"]) as s:
        entregas.confirmar_sin_qr(s, entrega, motivo="sin_qr", nota="No tiene el QR.")
    # CA-3: el reporte solo no confirma, y reportada no es un estado final: la entidad la ve para revisarla (CA-4).
    assert fila_de(personas, entrega)["estado"] == "reportada" and confirmadas_por_zona(personas) == antes
    with datos.sesion(personas["entidad_a"]) as s:
        assert {f["id"]: f["estado"] for f in entregas.lista_de_jornada(s, UUID(ids.j("a2")))}[str(entrega)] == "reportada"
        reportadas = {f["id"] for f in entregas.listar_entregas(s, jornada_id=ids.j("a2")) if f["estado"] == "reportada"}
    assert str(entrega) in reportadas
    # CA-2: un QR ajeno o desconocido no la confirma; el de la persona correcta, sí.
    with datos.sesion(personas["entregador_a3"]) as s:
        for codigo in (ajeno, "QRS-INVENTADO"):
            with pytest.raises(Conflicto) as e:
                entregas.confirmar_con_qr(s, entrega, codigo)
            assert str(e.value) == AJENO
    assert fila_de(personas, entrega)["estado"] == "reportada"
    with datos.sesion(personas["entregador_a3"]) as s:
        assert entregas.confirmar_con_qr(s, entrega, qr)["estado"] == "confirmada"
    assert [(h["estado_anterior"], h["estado_nuevo"]) for h in historial_de(personas, entrega)] == [
        ("en_camino", "reportada"), ("reportada", "confirmada")]
    assert historial_de(personas, entrega)[-1]["via"] == "qr"
    assert total_confirmadas(personas) == sum(z["entregas"] for z in antes.values()) + 1
    assert probabilidad(personas, ids, "z1-07") == pytest.approx(0.95)
    assert fila_de(personas, str(otra))["estado"] == "asignada", "ninguna otra entrega se movió"


def test_el_procedimiento_alternativo_pide_motivo_de_la_lista_nota_breve_y_un_estado_que_lo_admita(backend, personas, ids):
    entrega, asignada, confirmada = en_camino(ids), UUID(ids.entrega("a2", "z1-08")), UUID(ids.entrega("a2", "z1-01"))
    with datos.sesion(personas["entregador_a3"]) as s:
        for motivo, nota in (("no_quiso", "x"), ("", "x"), ("sin_qr", ""), ("sin_qr", "   "), ("sin_qr", "x" * 281)):
            with pytest.raises(ValorInvalido):
                entregas.confirmar_sin_qr(s, entrega, motivo=motivo, nota=nota)
    with datos.sesion(personas["entregador_a2"]) as s:
        with pytest.raises(Conflicto, match="no admite el procedimiento alternativo"):
            entregas.confirmar_sin_qr(s, asignada, motivo="sin_qr", nota="x")
    with pytest.raises(Conflicto, match=CONFIRMADA):
        with datos.sesion(personas["entregador_a2"]) as s:
            entregas.confirmar_sin_qr(s, confirmada, motivo="sin_qr", nota="x")
    with datos.sesion(personas["entidad_a"]) as s, pytest.raises(Prohibido):
        entregas.confirmar_sin_qr(s, entrega, motivo="sin_qr", nota="x")  # lo inicia el entregador
    assert fila_de(personas, entrega)["estado"] == "en_camino"


# ------------------------------------------------------------- CA-20, CL-7

def test_ca20_se_desestima_una_observacion_y_la_entrega_vuelve_al_estado_que_tenia(backend, personas, ids):
    entrega = en_camino(ids)
    with datos.sesion(personas["entregador_a3"]) as s:
        entregas.confirmar_con_qr(s, entrega, qr_de(personas, ids.b("z1-07")), aceptacion_beneficiario=False)
    with datos.sesion(personas["entidad_a"]) as s:
        fila = entregas.resolver_observacion(s, entrega, resultado="se_desestima", motivo="El beneficiario aclaró que sí aceptó.")
        with pytest.raises(Conflicto):  # una observación se resuelve una vez
            entregas.resolver_observacion(s, entrega, resultado="se_sostiene", motivo="Otra vez.")
    assert fila["estado"] == "en_camino"
    ultimo = historial_de(personas, entrega)[-1]
    assert (ultimo["estado_anterior"], ultimo["estado_nuevo"], ultimo["resolucion"], ultimo["rol"]) == (
        "observada", "en_camino", "se_desestima", "entidad")
    assert ultimo["motivo"] == "El beneficiario aclaró que sí aceptó."
    assert next(f for f in auditoria_de(personas, entrega) if f["accion"] == "entrega.resolver")["detalle"]["resultado"] == "se_desestima"


def test_ca20_se_sostiene_y_la_entrega_sigue_observada_sin_contar(backend, personas, ids):
    visto = capturar()
    entrega = UUID(ids.entrega("a2", "z1-06"))
    with datos.sesion(personas["entregador_a2"]) as s:
        entregas.confirmar_sin_qr(s, entrega, motivo="sin_qr", nota="Sin QR.")
    with datos.sesion(personas["entidad_a"]) as s:  # la entidad la revisa y la deja observada
        assert entregas.cambiar_estado(s, entrega, "observada")["estado"] == "observada"
    visto.clear()
    with datos.sesion(personas["entidad_a"]) as s:
        assert entregas.resolver_observacion(s, entrega, resultado="se_sostiene", motivo="No hay evidencia.")["estado"] == "observada"
        with pytest.raises(Conflicto, match="ya fue resuelta"):
            entregas.resolver_observacion(s, entrega, resultado="se_desestima", motivo="Cambié de opinión.")
    ultimo = historial_de(personas, entrega)[-1]
    assert (ultimo["estado_anterior"], ultimo["estado_nuevo"], ultimo["resolucion"]) == ("observada", "observada", "se_sostiene")
    assert visto == [], "no cambió de estado: ningún aviso"
    assert probabilidad(personas, ids, "z1-06") == 0.0


def test_ca20_una_confirmacion_alternativa_observada_y_desestimada_vuelve_a_reportada_y_nunca_a_confirmada(backend, personas, ids):
    entrega = en_camino(ids)
    with datos.sesion(personas["entregador_a3"]) as s:
        entregas.confirmar_sin_qr(s, entrega, motivo="sin_telefono", nota="No tiene celular.")
    with datos.sesion(personas["entidad_a"]) as s:
        entregas.cambiar_estado(s, entrega, "observada")
        assert entregas.resolver_observacion(s, entrega, resultado="se_desestima", motivo="Se verificó la entrega.")["estado"] == "reportada"
    assert fila_de(personas, entrega)["estado"] == "reportada"
    assert probabilidad(personas, ids, "z1-07") == pytest.approx(0.60)  # reportada pesa medio, no alto
    assert "confirmada" not in {h["estado_nuevo"] for h in historial_de(personas, entrega)}


def test_ca20_sin_historial_la_desestimacion_vuelve_a_reportada_y_lo_dice(backend, personas, ids):
    entrega = UUID(ids.entrega("a2", "z1-10"))  # observada de la semilla: no trae historial
    with datos.sesion(personas["entidad_a"]) as s:
        assert entregas.resolver_observacion(s, entrega, resultado="se_desestima", motivo="Revisada.")["estado"] == "reportada"
    assert historial_de(personas, entrega)[-1]["estado_previo_sin_historial"] is True


def test_ca20_y_cl7_quien_resuelve_y_que_resuelve(backend, personas, ids):
    observada, confirmada = UUID(ids.entrega("a2", "z1-10")), UUID(ids.entrega("a2", "z1-01"))
    with datos.sesion(personas["entidad_a"]) as s:
        for resultado, motivo in (("quizas", "x"), ("se_sostiene", ""), ("se_sostiene", "   ")):
            with pytest.raises(ValorInvalido):
                entregas.resolver_observacion(s, observada, resultado=resultado, motivo=motivo)
        with pytest.raises(Conflicto, match="observada"):  # solo se resuelve una observada
            entregas.resolver_observacion(s, confirmada, resultado="se_sostiene", motivo="x")
    with datos.sesion(personas["entidad_b"]) as s, pytest.raises(NoEncontrado):  # CL-7: otra entidad
        entregas.resolver_observacion(s, observada, resultado="se_sostiene", motivo="x")
    for quien in ("entregador_a3", "comerciante_a"):
        with datos.sesion(personas[quien]) as s, pytest.raises(Prohibido):
            entregas.resolver_observacion(s, observada, resultado="se_sostiene", motivo="x")
    assert fila_de(personas, observada)["estado"] == "observada"


# --------------------------------------------------------------- CA-22

def test_ca22_un_entregador_desactivado_deja_sus_entregas_marcadas_y_la_entidad_las_atiende(backend, personas, ids):
    reportada, asignada, confirmada = (UUID(ids.entrega("a2", p)) for p in ("z1-06", "z1-08", "z1-01"))
    with datos.sesion(personas["admin_a"]) as s:  # se desactiva a Dos: su fila se anula, no se borra
        s.repo("identidad").anular("entregador", ids.entregador_de("a2"), "se retiró (FICTICIO)")
    with datos.sesion(personas["entidad_a"]) as s:
        lista = {f["id"]: f for f in entregas.lista_de_jornada(s, UUID(ids.j("a2")))}
    assert lista[str(reportada)]["marca"] == "entregador desactivado" and lista[str(reportada)]["entregador_desactivado"]
    assert lista[str(asignada)]["disponible_para_reasignar"] is True and lista[str(asignada)]["marca"] is None
    assert lista[str(confirmada)]["entregador_desactivado"] is False and lista[str(confirmada)]["marca"] is None
    assert lista[str(en_camino(ids))]["entregador_desactivado"] is False  # Tres sigue activo

    with datos.sesion(personas["entidad_a"]) as s:
        with pytest.raises(ValorInvalido):
            entregas.reasignar_entrega(s, reportada, UUID(ids.entregador_de("a3")), "  ")
        with pytest.raises(Conflicto):  # el nuevo entregador debe estar vigente
            entregas.reasignar_entrega(s, reportada, UUID(ids.entregador_de("a2")), "x")
        with pytest.raises(Conflicto, match="sigue activo"):
            entregas.reasignar_entrega(s, en_camino(ids), UUID(ids.entregador_de("a")), "x")
        with pytest.raises(Conflicto, match="sigue activo"):
            entregas.cancelar_entrega(s, en_camino(ids), "x")
        nueva = entregas.reasignar_entrega(s, reportada, UUID(ids.entregador_de("a3")), "Dos se retiró.")
        cancelada = entregas.cancelar_entrega(s, asignada, "Dos se retiró y la persona ya no está.")
    assert (nueva["entregador_id"], nueva["estado"]) == (ids.entregador_de("a3"), "reportada")
    assert cancelada["anulado_motivo"] == "cancelada: Dos se retiró y la persona ya no está." and cancelada["anulado_por"]
    assert fila_de(personas, str(asignada))["anulado_en"] is not None, "se anula, no se borra"
    assert historial_de(personas, reportada)[-1]["tipo"] == "reasignacion"
    assert [h["estado_nuevo"] for h in historial_de(personas, asignada)] == ["cancelada"]
    with datos.sesion(personas["entregador_a3"]) as s:  # el nuevo entregador la ve
        assert str(reportada) in {f["id"] for f in entregas.listar_entregas(s)}
    with datos.sesion(personas["entregador_a3"]) as s, pytest.raises(Prohibido):
        entregas.cancelar_entrega(s, en_camino(ids), "x")
    with datos.sesion(personas["entidad_b"]) as s, pytest.raises(NoEncontrado):
        entregas.reasignar_entrega(s, reportada, UUID(ids.entregador_de("b")), "x")


# ------------------------------------- Mis apoyos y observar (solo JSON: cruza organizaciones)

def entrega_de_juan(personas, ids) -> UUID:
    return UUID(ids.entregas[ids.juan])


def llevar_a_reportada(personas, ids) -> UUID:
    entrega = entrega_de_juan(personas, ids)  # asignada a Entregador Uno
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.cambiar_estado(s, entrega, "en_camino")
        entregas.cambiar_estado(s, entrega, "reportada")
    return entrega


def test_ca19_mis_apoyos_trae_solo_las_entregas_del_comerciante_reportadas_confirmadas_u_observadas(personas, ids):
    with datos.sesion(personas["comerciante_a"]) as s:
        assert entregas.mis_apoyos(s) == [], "su entrega está asignada: todavía no es un apoyo"
    entrega = llevar_a_reportada(personas, ids)
    with datos.sesion(personas["comerciante_a"]) as s:
        [fila] = entregas.mis_apoyos(s)
    assert fila == {"id": str(entrega), "estado": "reportada", "entidad": ALCALDIA, "apoyo": fila["apoyo"],
                    "fecha": fila["fecha"], "puede_reportar": True}
    assert fila["apoyo"] != "sin dato"
    privado = {"probabilidad", "porcentaje", "motivos", "beneficiario_id", "entregador_id", "organizacion_id", "puntaje"}
    assert not privado & set(fila)
    for quien in ("entidad_a", "entregador_a", "admin_a"):
        with datos.sesion(personas[quien]) as s:
            assert entregas.mis_apoyos(s) == []  # como toda lectura: lista vacía para otros roles


def test_ca13_no_recibi_pasa_la_entrega_reportada_a_observada_y_deja_de_sumar(personas, ids):
    visto = capturar()
    entrega = llevar_a_reportada(personas, ids)
    tipo, programa = apoyo_de(personas, entrega)
    with datos.sesion(personas["entidad_a"]) as s:
        antes = puntaje.puntaje_de(s, UUID(ids.juan), tipo, UUID(programa))["probabilidad"]
    visto.clear()
    with datos.sesion(personas["comerciante_a"]) as s:
        fila = entregas.observar_entrega(s, entrega, motivo="no_recibi", nota="Nunca llegó nadie al local.", clave_idempotencia="k-obs")
        assert entregas.observar_entrega(s, entrega, motivo="no_recibi", nota="Otra nota.", clave_idempotencia="k-obs") == fila
        with pytest.raises(Conflicto):  # ya está en revisión
            entregas.observar_entrega(s, entrega, motivo="problema", nota="Otra vez.")
        assert [f["estado"] for f in entregas.mis_apoyos(s)] == ["observada"] and fila["puede_reportar"] is False
    assert fila_de(personas, entrega)["estado"] == "observada"
    with datos.sesion(personas["entidad_a"]) as s:
        despues = puntaje.puntaje_de(s, UUID(ids.juan), tipo, UUID(programa))["probabilidad"]
    assert antes > 0 and despues == 0.0, "observada deja de sumar al puntaje"
    ultimo = historial_de(personas, entrega)[-1]
    assert (ultimo["estado_anterior"], ultimo["estado_nuevo"], ultimo["rol"], ultimo["motivo"], ultimo["nota"]) == (
        "reportada", "observada", "comerciante", "no_recibi", "Nunca llegó nadie al local.")
    assert visto == [("reportada", "observada")], "la repetición con la misma clave no agrega otro aviso"
    asientos = [f for f in auditoria_de(personas, entrega) if f["accion"] == "entrega.observar"]
    assert any(f["detalle"].get("actor_usuario_id") == str(personas["comerciante_a"].usuario_id) for f in asientos)
    assert "Nunca llegó" not in json.dumps(asientos, ensure_ascii=False), "la nota no va a la auditoría"


def test_cl5_una_entrega_confirmada_que_el_beneficiario_reporta_deja_de_contar_como_verificada(personas, ids):
    entrega = entrega_de_juan(personas, ids)
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.cambiar_estado(s, entrega, "en_camino")
        entregas.confirmar_con_qr(s, entrega, qr_de(personas, ids.juan))
    antes = total_confirmadas(personas)
    with datos.sesion(personas["comerciante_a"]) as s:
        assert [f["estado"] for f in entregas.mis_apoyos(s)] == ["confirmada"]
        assert entregas.observar_entrega(s, entrega, motivo="problema", nota="Faltaron productos.")["estado"] == "observada"
    assert total_confirmadas(personas) == antes - 1
    with datos.sesion(personas["entidad_a"]) as s:  # se desestima: vuelve a confirmada y a contar
        assert entregas.resolver_observacion(s, entrega, resultado="se_desestima", motivo="Se revisó con la entidad.")["estado"] == "confirmada"
    assert total_confirmadas(personas) == antes


def test_107_ca2_la_persona_confirma_desde_su_celular_la_entrega_reportada_sin_qr(personas, ids):
    entrega = entrega_de_juan(personas, ids)  # asignada a Entregador Uno
    qr = qr_de(personas, ids.juan)
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.cambiar_estado(s, entrega, "en_camino")
        assert entregas.confirmar_sin_qr(s, entrega, motivo="sin_telefono", nota="El teléfono no prende.")["estado"] == "reportada"
    with datos.sesion(personas["comerciante_a"]) as s:
        assert [f["estado"] for f in entregas.mis_apoyos(s)] == ["reportada"]
        assert entregas.aceptaciones_pendientes(s) == [], "sin escaneo del QR no hay nada que aceptar"
        with pytest.raises(Conflicto, match="No hay un escaneo vigente"):
            entregas.aceptar_confirmacion_como_beneficiario(s, entrega)
    assert fila_de(personas, entrega)["estado"] == "reportada", "el reporte solo no confirma"
    with datos.sesion(personas["entregador_a"]) as s:  # la persona está presente con su QR
        entregas.escanear_qr(s, entrega, qr)
    with datos.sesion(personas["comerciante_a"]) as s:
        [pendiente] = entregas.aceptaciones_pendientes(s)
        assert pendiente["estado"] == "reportada"
        assert entregas.aceptar_confirmacion_como_beneficiario(s, entrega)["estado"] == "confirmada"
    assert [(h["estado_anterior"], h["estado_nuevo"]) for h in historial_de(personas, entrega)] == [
        ("asignada", "en_camino"), ("en_camino", "reportada"), ("reportada", "confirmada")]


def test_cl8_reportar_una_entrega_ajena_o_inexistente_responde_que_no_existe(personas, ids):
    ajena = UUID(ids.entrega("a2", "z1-06"))  # reportada, de otra persona
    with datos.sesion(personas["comerciante_a"]) as s:
        for objetivo in (ajena, UUID(int=7)):
            with pytest.raises(NoEncontrado):
                entregas.observar_entrega(s, objetivo, motivo="problema", nota="No es mía.")
    assert fila_de(personas, ajena)["estado"] == "reportada"
    with datos.sesion(personas["comerciante_a"]) as s:
        with pytest.raises(ValorInvalido):
            entregas.observar_entrega(s, entrega_de_juan(personas, ids), motivo="no_se", nota="x")
        with pytest.raises(ValorInvalido):
            entregas.observar_entrega(s, entrega_de_juan(personas, ids), motivo="problema", nota=" ")
        with pytest.raises(Conflicto):  # asignada: todavía no es un apoyo
            entregas.observar_entrega(s, entrega_de_juan(personas, ids), motivo="problema", nota="x")
    with datos.sesion(personas["entidad_a"]) as s, pytest.raises(Prohibido):
        entregas.observar_entrega(s, ajena, motivo="problema", nota="x")


# --------------------------------------------------------------------- rutas

def test_las_rutas_del_entregador_recorren_el_escaneo_con_los_textos_del_issue(api, personas, ids):
    tres, entrega = cab(personas["entregador_a3"]), ids.entrega("a2", "z1-07")
    base = f"/api/entregas/entregas/{entrega}"
    qr, ajeno = qr_de(personas, ids.b("z1-07")), qr_de(personas, ids.b("z1-08"))
    simulado = qr_simulado_de(personas, ids.b("z1-07"))  # 106 CA-1: el simulado válido recibe el mismo rechazo
    for codigo in (ajeno, "no-existe", simulado):
        r = api.post(f"{base}/escaneo", json={"codigo_qr": codigo}, headers=tres)
        assert (r.status_code, r.json()["detail"]) == (409, AJENO)
    r = api.post(f"{base}/confirmacion", json={"codigo_qr": simulado}, headers={**tres, "Idempotency-Key": "ruta-0"})
    assert (r.status_code, r.json()["detail"]) == (409, AJENO) and simulado not in r.text
    escaneo = api.post(f"{base}/escaneo", json={"codigo_qr": qr}, headers=tres)
    assert escaneo.status_code == 200 and set(escaneo.json()) == {"negocio", "apoyo", "entidad"} and qr not in escaneo.text
    assert api.post(f"{base}/escaneo", json={"codigo_qr": qr}, headers=cab(personas["entregador_a2"])).status_code == 404  # CA-15
    assert api.post(f"{base}/escaneo", json={"codigo_qr": qr}).status_code == 401
    primera = api.post(f"{base}/confirmacion", json={"codigo_qr": qr}, headers={**tres, "Idempotency-Key": "ruta-1"})
    assert primera.status_code == 200 and primera.json()["estado"] == "confirmada"
    repetida = api.post(f"{base}/confirmacion", json={"codigo_qr": qr}, headers={**tres, "Idempotency-Key": "ruta-1"})
    assert repetida.json() == primera.json()  # CL-4: reintentar no duplica
    nueva = api.post(f"{base}/confirmacion", json={"codigo_qr": qr}, headers={**tres, "Idempotency-Key": "ruta-2"})
    assert (nueva.status_code, nueva.json()["detail"]) == (409, CONFIRMADA)
    historial = api.get(f"{base}/historial", headers=cab(personas["entidad_a"]))
    assert historial.status_code == 200 and historial.json()["total"] == 1 and qr not in historial.text
    assert api.get(f"{base}/historial", headers=tres).status_code == 403
    estado = api.post(f"/api/entregas/entregas/{ids.entrega('a2', 'z1-08')}/estado", json={"estado": "en_camino"},
                      headers={**cab(personas["entregador_a2"]), "Idempotency-Key": "ruta-3"})
    assert estado.status_code == 200 and estado.json()["estado"] == "en_camino"


def test_las_rutas_rechazan_confirmar_por_el_estado_y_las_transiciones_invalidas(api, personas, ids):
    dos, entrega = cab(personas["entregador_a2"]), ids.entrega("a2", "z1-08")
    ruta = f"/api/entregas/entregas/{entrega}/estado"
    assert api.post(ruta, json={"estado": "confirmada"}, headers=dos).status_code == 403  # CA-10
    assert api.post(ruta, json={"estado": "reportada"}, headers=dos).status_code == 409  # CA-11
    assert api.post(f"/api/entregas/entregas/{ids.entrega('a2', 'z1-09')}/estado", json={"estado": "reportada"},
                    headers=cab(personas["entidad_a"])).status_code == 409
    # Ninguna ruta de entregas cambia datos con otro método que POST: no hay PUT, PATCH ni DELETE.
    metodos = {m for p, acciones in api.app.openapi()["paths"].items() if p.startswith("/api/entregas") for m in acciones}
    assert metodos == {"get", "post"}


def test_las_rutas_de_la_alternativa_la_resolucion_y_el_entregador_desactivado(api, personas, ids):
    tres, alcaldia, admin = cab(personas["entregador_a3"]), cab(personas["entidad_a"]), cab(personas["admin_a"])
    entrega = ids.entrega("a2", "z1-07")
    r = api.post(f"/api/entregas/entregas/{entrega}/confirmacion-alternativa",
                 json={"motivo": "sin_qr", "nota": "No tiene el QR."}, headers=tres)
    assert (r.status_code, r.json()["estado"]) == (200, "reportada")  # 107 CA-1
    assert api.post(f"/api/entregas/entregas/{entrega}/confirmacion-alternativa",
                    json={"motivo": "otro", "nota": "x"}, headers=tres).status_code == 422
    historial = api.get(f"/api/entregas/entregas/{entrega}/historial", headers=alcaldia).json()["datos"]
    assert [(h["estado_nuevo"], h["motivo"], h["nota"]) for h in historial] == [("reportada", "sin_qr", "No tiene el QR.")]
    assert api.post(f"/api/entregas/entregas/{entrega}/resolucion",
                    json={"resultado": "se_desestima", "motivo": "Aún no está observada."}, headers=alcaldia).status_code == 409
    assert api.post(f"/api/entregas/entregas/{entrega}/estado", json={"estado": "observada"}, headers=alcaldia).json()["estado"] == "observada"
    resolucion = api.post(f"/api/entregas/entregas/{entrega}/resolucion",
                          json={"resultado": "se_desestima", "motivo": "Revisada."}, headers=alcaldia)
    assert (resolucion.status_code, resolucion.json()["estado"]) == (200, "reportada")
    assert api.post(f"/api/entregas/entregas/{entrega}/resolucion", json={"resultado": "se_sostiene", "motivo": "x"},
                    headers=cab(personas["entidad_b"])).status_code == 404  # CL-7
    assert api.post(f"/api/entregas/entregas/{entrega}/resolucion", json={"resultado": "se_sostiene", "motivo": "x"},
                    headers=tres).status_code == 403
    # Se desactiva a Tres (por la base, como lo haría el administrador): su entrega reportada queda marcada.
    with datos.sesion(personas["admin_a"]) as s:
        s.repo("identidad").anular("entregador", ids.entregador_de("a3"), "se retiró (FICTICIO)")
    lista = api.get(f"/api/entregas/jornadas/{ids.j('a2')}/entregas", headers=alcaldia).json()
    marcada = next(f for f in lista["datos"] if f["id"] == entrega)
    assert marcada["marca"] == "entregador desactivado" and "seudonimo_documento" not in marcada
    assert api.get(f"/api/entregas/jornadas/{ids.j('a2')}/entregas", headers=tres).status_code == 403
    nuevo = api.post(f"/api/entregas/entregas/{entrega}/reasignacion",
                     json={"entregador_id": ids.entregador_de("a2"), "motivo": "Tres se retiró."}, headers=alcaldia)
    assert (nuevo.status_code, nuevo.json()["entregador_id"]) == (200, ids.entregador_de("a2"))
    assert api.post(f"/api/entregas/entregas/{entrega}/cancelacion", json={"motivo": "x"}, headers=alcaldia).status_code == 409
    assert api.get("/api/auditoria/eventos", headers=admin).json()["total"] > 0


def test_las_rutas_de_mis_apoyos(api, personas, ids):
    juan, entrega = cab(personas["comerciante_a"]), llevar_a_reportada(personas, ids)
    lista = api.get("/api/entregas/mis-apoyos", headers=juan)
    assert lista.status_code == 200 and lista.json()["total"] == 1 and lista.json()["datos"][0]["entidad"] == ALCALDIA
    for quien in ("entidad_a", "entregador_a"):
        assert api.get("/api/entregas/mis-apoyos", headers=cab(personas[quien])).json()["datos"] == []
    assert api.get("/api/entregas/mis-apoyos").status_code == 401
    ajena = api.post(f"/api/entregas/mis-apoyos/{ids.entrega('a2', 'z1-06')}/observacion",
                     json={"motivo": "problema", "nota": "No es mía."}, headers=juan)
    assert (ajena.status_code, ajena.json()["detail"]) == (404, "No encontrado.")  # CL-8
    assert api.post(f"/api/entregas/mis-apoyos/{entrega}/observacion", json={"motivo": "problema", "nota": ""},
                    headers=juan).status_code == 422
    ok = api.post(f"/api/entregas/mis-apoyos/{entrega}/observacion",
                  json={"motivo": "problema", "nota": "Faltaron productos."}, headers={**juan, "Idempotency-Key": "obs-1"})
    assert (ok.status_code, ok.json()["estado"]) == (200, "observada")
    assert api.post(f"/api/entregas/mis-apoyos/{entrega}/observacion", json={"motivo": "problema", "nota": "Otra."},
                    headers={**juan, "Idempotency-Key": "obs-1"}).json() == ok.json()


def test_ca16_el_codigo_no_vuelve_en_la_respuesta_de_un_rechazo(api, personas, ids):
    entrega, tres = ids.entrega("a2", "z1-07"), cab(personas["entregador_a3"])
    r = api.post(f"/api/entregas/entregas/{entrega}/escaneo", json={"codigo_qr": "QRS-SECRETO", "extra": 1}, headers=tres)
    assert r.status_code == 409 and "QRS-SECRETO" not in r.text


@pytest.mark.postgres
def test_en_postgres_no_se_confirma_con_un_entregador_distinto_del_vigente(base_pg, personas, ids):
    """Simula la carrera: la escritura de la confirmación trae el entregador que validó y la entrega ya es de otro."""
    from app.nucleo.datos.postgres_store import AlmacenPostgres

    almacen = AlmacenPostgres(base_pg.pool)
    entrega = ids.entrega("a2", "z1-07")  # en camino, del entregador a3
    with almacen.sesion(personas["entidad_a"]) as s, pytest.raises(ValorInvalido, match="cambió de entregador"):
        s.repo("entregas").actualizar("entrega", entrega, {"estado": "reportada", "entregador_id": ids.entregador_de("a2")})
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("entregas").obtener("entrega", entrega)["estado"] == "en_camino"
