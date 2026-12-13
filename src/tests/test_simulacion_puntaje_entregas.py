"""Puntaje y entregas simulados: la fórmula del ADR 0007 y el recorrido de una entrega."""

from __future__ import annotations

import json
from uuid import UUID, uuid4

import pytest

from app.modulos.conciliacion import contrato as conciliacion
from app.modulos.entregas import contrato as entregas
from app.modulos.identidad import contrato as identidad
from app.modulos.puntaje import contrato as puntaje
from app.modulos.registro import contrato as registro
from app.nucleo import datos, eventos
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, ValorInvalido

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

KIT_ALIMENTOS = "kit de alimentos"


def p_de(sesion, ids, persona: str, programa: str, tipo: str = KIT_ALIMENTOS) -> dict:
    return puntaje.puntaje_de(sesion, UUID(ids.b(persona)), tipo, UUID(ids.programa(programa)))


# -------------------------------------------------------------------- puntaje

@pytest.mark.parametrize("persona,esperado", [
    ("z3-11", 0.0),    # Gina: solo una entrega programada, que pesa 0
    ("z3-10", 0.60),   # Hugo: entrega reportada
    ("z3-09", 0.70),   # Fabio: ayuda histórica de certeza 0,7 sin vincular, coincidencia exacta pendiente
    ("z3-08", 0.90),   # Elena: ayuda histórica vinculada de certeza 0,9
    ("z3-07", 0.95),   # Diego: entrega confirmada en otra entidad
    ("z3-01", 0.95),   # una entrega confirmada propia
])
def test_el_puntaje_sale_de_la_formula_del_adr_0007(personas, ids, persona, esperado):
    with datos.sesion(personas["entidad_a"]) as s:
        fila = p_de(s, ids, persona, "a3")
    assert fila["probabilidad"] == pytest.approx(esperado)
    assert fila["porcentaje"] == pytest.approx(esperado * 100, abs=0.05)
    assert 0 <= fila["probabilidad"] < 1 or fila["probabilidad"] == 0


def test_varias_evidencias_se_combinan_como_causas_independientes(personas, ids):
    # Camila: entrega confirmada propia (0,95) y un bono de arriendo de la Fundación (0,7): 1 - 0,05 x 0,3.
    with datos.sesion(personas["entidad_a"]) as s:
        fila = p_de(s, ids, "z2-01", "a2", "bono de arriendo")
    assert fila["probabilidad"] == pytest.approx(1 - 0.05 * 0.30)
    propias = [m for m in fila["motivos"] if m["origen"] == "propia" and m["cuenta"]]
    assert [(m["tipo"], m["factor"], m["acumulado"]) for m in propias] == [("entrega confirmada", 0.95, 0.95)]


def test_un_beneficiario_sin_evidencias_tiene_cero_y_el_aviso_dice_que_no_es_prueba(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        fila = p_de(s, ids, "z4-03", "a3")
    assert fila["probabilidad"] == 0.0 and fila["motivos"] == []
    assert "no prueba de que no haya recibido" in fila["aviso"]


def test_el_puntaje_es_por_tipo_de_apoyo(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        assert p_de(s, ids, "z1-01", "a", "kit de recuperación")["probabilidad"] == pytest.approx(0.95)
        assert p_de(s, ids, "z1-01", "a3", KIT_ALIMENTOS)["probabilidad"] == 0.0  # una entrega de otro apoyo no lo mueve


def test_los_motivos_propios_traen_su_detalle_y_las_que_no_cuentan_su_razon(personas, ids):
    with datos.sesion(personas["entidad_b"]) as s:  # Lucía, de la Fundación
        fila = puntaje.puntaje_de(s, UUID(ids.b("lucia")), KIT_ALIMENTOS, UUID(ids.programa("b")))
    assert fila["probabilidad"] == pytest.approx(0.60)
    por_razon = {m["razon"]: m for m in fila["motivos"] if not m["cuenta"]}
    assert set(por_razon) == {"fuera del periodo", "sin fecha"}  # lo de octubre y lo que no trae fecha
    reportada = next(m for m in fila["motivos"] if m["cuenta"])
    assert (reportada["tipo"], reportada["peso"], reportada["certeza"], reportada["factor"]) == ("entrega reportada", 0.6, 1.0, 0.6)
    assert por_razon["fuera del periodo"]["archivo_origen"] == "fundacion_esperanza_octubre_ficticio.csv"


def test_la_evidencia_de_otra_entidad_suma_pero_no_revela_nada(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        diego = p_de(s, ids, "z3-07", "a3")
    assert diego["probabilidad"] == pytest.approx(0.95)  # el total la incluye
    assert [m for m in diego["motivos"] if m["cuenta"]] == [
        {"origen": "otra entidad", "tipo": "evidencia de otra entidad", "cuenta": True}
    ]
    assert [m["razon"] for m in diego["motivos"] if not m["cuenta"]] == ["programada"]  # solo lo propio no cuenta
    texto = json.dumps(diego["motivos"])
    for dato in ("Fundación", "Fundacion", "fundacion_esperanza", "2026-11-22", "0.95", "confirmada", "entrega"):
        assert dato not in texto.replace("entrega programada", ""), dato  # ni entidad, ni apoyo, ni fecha, ni factor


def test_un_registro_repetido_en_la_misma_fecha_cuenta_una_vez_con_el_mayor_factor(personas, ids):
    base = {"beneficiario_id": ids.b("z4-03"), "ciudad": "Cali", "tipo_apoyo": KIT_ALIMENTOS, "fecha": "2026-11-30",
            "estado_entrega": "entregado", "archivo_origen": "prueba_ficticia.csv"}
    with datos.sesion(personas["entidad_a"]) as s:
        s.repo("ingesta").insertar("registro_ayuda", {**base, "certeza": 0.5})
        s.repo("ingesta").insertar("registro_ayuda", {**base, "certeza": 0.8})
        fila = p_de(s, ids, "z4-03", "a3")
    assert fila["probabilidad"] == pytest.approx(0.8)
    assert [m["razon"] for m in fila["motivos"] if not m["cuenta"]] == ["duplicada"]


def test_la_certeza_de_una_fuente_se_topa_en_0_90_para_que_una_entrega_confirmada_pese_mas(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        s.repo("ingesta").insertar("registro_ayuda", {
            "beneficiario_id": ids.b("z4-03"), "ciudad": "Cali", "tipo_apoyo": KIT_ALIMENTOS, "fecha": "2026-11-30",
            "estado_entrega": "entregado", "archivo_origen": "prueba_ficticia.csv", "certeza": 1.0})
        assert p_de(s, ids, "z4-03", "a3")["probabilidad"] == pytest.approx(0.90)
        assert puntaje.CERTEZA_MAXIMA_DE_FUENTE < puntaje.PESO_ENTREGA_CONFIRMADA


def test_repetir_el_recalculo_no_cambia_el_resultado_y_una_evidencia_nueva_nunca_lo_baja(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        antes = puntaje.recalcular(s, UUID(ids.b("z3-09")))
        assert puntaje.recalcular(s, UUID(ids.b("z3-09"))) == antes
        fabio_antes = next(f for f in antes if f["programa_id"] == ids.programa("a3"))["probabilidad"]
        nueva = next(c for c in conciliacion.coincidencias_de(s, UUID(ids.b("z3-09"))))
        conciliacion.resolver_coincidencia(s, UUID(nueva["id"]), "confirmada")
        despues = next(f for f in puntaje.recalcular(s, UUID(ids.b("z3-09"))) if f["programa_id"] == ids.programa("a3"))["probabilidad"]
        assert despues >= fabio_antes


def test_recalcular_da_un_puntaje_por_programa_de_la_organizacion(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        filas = puntaje.recalcular(s, UUID(ids.b("z1-01")))
    assert [f["programa_id"] for f in filas] == sorted([ids.programa("a3"), ids.programa("a"), ids.programa("a2")],
                                                       key=lambda p: next(f["periodo_inicio"] + p for f in filas if f["programa_id"] == p))
    assert {f["tipo_apoyo"] for f in filas} == {KIT_ALIMENTOS, "kit de recuperación", "bono de arriendo"}


def test_rechazar_una_coincidencia_la_saca_del_puntaje(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        fabio = ids.b("z3-09")
        assert p_de(s, ids, "z3-09", "a3")["probabilidad"] == pytest.approx(0.70)
        coincidencia = conciliacion.coincidencias_de(s, UUID(fabio))[0]
        conciliacion.resolver_coincidencia(s, UUID(coincidencia["id"]), "rechazada")
        fila = p_de(s, ids, "z3-09", "a3")
    assert fila["probabilidad"] == 0.0
    assert sorted(m["razon"] for m in fila["motivos"] if not m["cuenta"]) == ["programada", "vínculo rechazado"]


def test_el_orden_va_de_menor_a_mayor_probabilidad_y_nunca_excluye(personas, ids):
    revueltos = [UUID(ids.b(c)) for c in ("z3-08", "z3-11", "z3-07", "z3-09", "z3-10")]
    with datos.sesion(personas["entidad_a"]) as s:
        orden = puntaje.ordenar_por_puntaje(s, UUID(ids.programa("a3")), revueltos)
        con_ajeno = puntaje.ordenar_por_puntaje(s, UUID(ids.programa("a3")), [*revueltos, UUID(ids.pedro)])
    assert orden == [UUID(ids.b(c)) for c in ("z3-11", "z3-10", "z3-09", "z3-08", "z3-07")]
    assert sorted(orden) == sorted(revueltos), "ordena y nunca excluye"
    assert len(con_ajeno) == 6 and UUID(ids.pedro) in con_ajeno  # quien no se ve desde esta sesión vale 0 y se queda


def test_el_orden_se_repite_igual_y_empata_por_identificador(personas, ids):
    todos = [UUID(ids.b(f"z4-0{k}")) for k in (1, 2, 3)]
    with datos.sesion(personas["entidad_a"]) as s:
        a = puntaje.ordenar_por_puntaje(s, UUID(ids.programa("a3")), todos)
        b = puntaje.ordenar_por_puntaje(s, UUID(ids.programa("a3")), list(reversed(todos)))
    assert a == b == sorted(todos, key=str)


def test_el_puntaje_solo_lo_ven_las_entidades_autorizadas(personas, ids):
    programa = UUID(ids.programa("a3"))
    for quien in ("entregador_a", "comerciante_a", "entregador_a2"):
        with datos.sesion(personas[quien]) as s:
            with pytest.raises(Prohibido):
                puntaje.puntaje_de(s, UUID(ids.juan), KIT_ALIMENTOS, programa)
            with pytest.raises(Prohibido):
                puntaje.recalcular(s, UUID(ids.juan))
            with pytest.raises(Prohibido):
                puntaje.ordenar_por_puntaje(s, programa, [UUID(ids.juan)])


def test_una_entidad_no_calcula_el_puntaje_de_beneficiarios_ni_programas_ajenos(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        assert puntaje.puntaje_de(s, UUID(ids.pedro), KIT_ALIMENTOS, UUID(ids.programa("a3"))) is None
        assert puntaje.puntaje_de(s, UUID(ids.juan), KIT_ALIMENTOS, UUID(ids.programa("b"))) is None
        with pytest.raises(NoEncontrado):
            puntaje.recalcular(s, UUID(ids.pedro))
        with pytest.raises(NoEncontrado):
            puntaje.ordenar_por_puntaje(s, UUID(ids.programa("b")), [UUID(ids.juan)])


# -------------------------------------------------------------------- entregas

def test_la_lista_de_la_jornada_sale_ordenada_por_puntaje(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        lista = entregas.lista_de_jornada(s, UUID(ids.j("a7")))
    assert [f["beneficiario_id"] for f in lista] == [ids.b(c) for c in ("z3-11", "z3-10", "z3-09", "z3-08", "z3-07")]
    assert all(f["jornada_id"] == ids.j("a7") for f in lista)


def test_la_lista_no_excluye_a_nadie_por_su_puntaje_y_las_canceladas_se_piden_aparte(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        vigentes = entregas.lista_de_jornada(s, UUID(ids.j("a2")))
        todas = entregas.lista_de_jornada(s, UUID(ids.j("a2")), incluir_anuladas=True)
    assert len(vigentes) == 10 and len(todas) == 11
    anulada = next(f for f in todas if f["anulado_en"])
    assert anulada["anulado_motivo"].startswith("cancelada:") and anulada["id"] not in {f["id"] for f in vigentes}
    assert vigentes[-1]["estado"] == "confirmada"  # las confirmadas (0,95) van al final
    assert {f["estado"] for f in vigentes[:2]} <= {"programada", "asignada", "en_camino", "observada"}


def test_la_lista_de_un_entregador_son_solo_sus_entregas_sin_puntaje(personas, ids):
    with datos.sesion(personas["entregador_a2"]) as s:
        lista = entregas.lista_de_jornada(s, UUID(ids.j("a2")))
        assert lista and {f["entregador_id"] for f in lista} == {ids.entregador_de("a2")}
        assert entregas.lista_de_jornada(s, UUID(ids.j("a7"))) == []  # una jornada sin entregas suyas no le muestra nada
    assert [f["id"] for f in lista] == sorted(f["id"] for f in lista), "sin puntaje: en el orden de la base"


def test_la_lista_pide_una_jornada_visible(personas, ids):
    with datos.sesion(personas["entidad_b"]) as s:
        with pytest.raises(NoEncontrado):
            entregas.lista_de_jornada(s, UUID(ids.j("a7")))
        assert len(entregas.lista_de_jornada(s, UUID(ids.j("b1")))) == 3


def test_crear_una_jornada_valida_el_programa_y_la_zona(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        nueva = entregas.crear_jornada(s, programa_id=UUID(ids.programa("a2")), zona_codigo="CALI-006",
                                       nombre="Jornada nueva (FICTICIO)", fecha=__import__("datetime").date(2027, 1, 15))
        assert (nueva["zona_codigo"], nueva["fecha"], nueva["organizacion_id"]) == ("CALI-006", "2027-01-15", ids.org_a)
        with pytest.raises(NoEncontrado):
            entregas.crear_jornada(s, programa_id=UUID(ids.programa("b")), zona_codigo="CALI-006",
                                   nombre="Ajena (FICTICIO)", fecha=__import__("datetime").date(2027, 1, 15))
        with pytest.raises(NoEncontrado):
            entregas.crear_jornada(s, programa_id=UUID(ids.programa("a2")), zona_codigo="CALI-999",
                                   nombre="Sin zona (FICTICIO)", fecha=__import__("datetime").date(2027, 1, 15))
    with datos.sesion(personas["entregador_a"]) as s, pytest.raises(NoEncontrado):
        entregas.crear_jornada(s, programa_id=UUID(ids.programa("a2")), zona_codigo="CALI-006",
                               nombre="Sin permiso (FICTICIO)", fecha=__import__("datetime").date(2027, 1, 15))


def capturar() -> list:
    visto: list = []
    eventos.suscribir(eventos.EntregaCambioEstado, lambda e, s: visto.append((e.estado_anterior, e.estado_nuevo)))
    return visto


def test_asignar_entregador_pasa_a_asignada_y_repetir_no_duplica(personas, ids):
    visto = capturar()
    entrega = UUID(ids.entrega("a2", "z1-09"))  # programada, sin entregador
    with datos.sesion(personas["entidad_a"]) as s:
        asignada = entregas.asignar_entregador(s, entrega, UUID(ids.entregador_de("a3")))
        assert (asignada["estado"], asignada["entregador_id"]) == ("asignada", ids.entregador_de("a3"))
        assert entregas.asignar_entregador(s, entrega, UUID(ids.entregador_de("a3"))) == asignada
        assert len(entregas.historial_de_entrega(s, entrega)) == 1
        reasignada = entregas.asignar_entregador(s, entrega, UUID(ids.entregador_de("a2")))
        assert reasignada["entregador_id"] == ids.entregador_de("a2")
    assert visto == [("programada", "asignada")]


def test_asignar_entregador_rechaza_ajenos_y_entregas_que_ya_salieron(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        with pytest.raises(NoEncontrado):
            entregas.asignar_entregador(s, UUID(ids.entrega("a2", "z1-09")), UUID(ids.entregador_de("b")))
        with pytest.raises(Conflicto):
            entregas.asignar_entregador(s, UUID(ids.entrega("a2", "z1-07")), UUID(ids.entregador_de("a2")))  # en camino
        with pytest.raises(NoEncontrado):
            entregas.asignar_entregador(s, UUID(int=3), UUID(ids.entregador_de("a2")))


def test_el_entregador_recorre_sus_estados_y_cada_cambio_deja_un_evento(personas, ids):
    visto = capturar()
    entrega = UUID(ids.entrega("a2", "z1-08"))  # asignada a Dos
    with datos.sesion(personas["entregador_a2"]) as s:
        en_camino = entregas.cambiar_estado(s, entrega, "en_camino")
        assert en_camino["estado"] == "en_camino"
        assert entregas.cambiar_estado(s, entrega, "en_camino") == en_camino  # repetir no duplica
        reportada = entregas.cambiar_estado(s, entrega, "reportada")
        assert reportada["estado"] == "reportada"
        historial = entregas.historial_de_entrega(s, entrega)
    assert [(h["estado_anterior"], h["estado_nuevo"]) for h in historial] == [("asignada", "en_camino"), ("en_camino", "reportada")]
    assert all(h["rol"] == "entregador" for h in historial)
    assert visto == [("asignada", "en_camino"), ("en_camino", "reportada")]
    with datos.sesion(personas["entidad_a"]) as s:  # el cambio quedó en la base, no solo en el historial
        assert next(f for f in entregas.listar_entregas(s, jornada_id=ids.j("a2")) if f["id"] == str(entrega))["estado"] == "reportada"


def test_un_entregador_no_toca_entregas_ajenas_ni_estados_que_no_son_suyos(personas, ids):
    entrega = UUID(ids.entrega("a2", "z1-08"))  # es de Dos
    with datos.sesion(personas["entregador_a3"]) as s, pytest.raises(NoEncontrado):
        entregas.cambiar_estado(s, entrega, "en_camino")
    with datos.sesion(personas["entregador_a2"]) as s:
        for estado in ("observada", "asignada", "programada", "cancelada"):
            with pytest.raises(Prohibido):
                entregas.cambiar_estado(s, entrega, estado)


def test_las_transiciones_siguen_el_diagrama_de_estados(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        with pytest.raises(Conflicto):
            entregas.cambiar_estado(s, UUID(ids.entrega("a2", "z1-09")), "reportada")  # programada no salta a reportada
        with pytest.raises(Conflicto):
            entregas.cambiar_estado(s, UUID(ids.entrega("a2", "z1-09")), "asignada")  # sin entregador
        with pytest.raises(Conflicto):
            entregas.cambiar_estado(s, UUID(ids.entrega("a2", "z1-10")), "reportada")  # observada ya no avanza
        assert entregas.cambiar_estado(s, UUID(ids.entrega("a2", "z1-06")), "observada")["estado"] == "observada"  # reportada
        assert entregas.cambiar_estado(s, UUID(ids.entrega("a2", "z1-01")), "observada")["estado"] == "observada"  # confirmada
        with pytest.raises(ValorInvalido):
            entregas.cambiar_estado(s, UUID(ids.entrega("a2", "z1-09")), "entregada_y_listo")


def test_nada_llega_a_confirmada_sin_un_qr(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        for persona in ("z1-07", "z1-06", "z1-08"):
            with pytest.raises(Prohibido):
                entregas.cambiar_estado(s, UUID(ids.entrega("a2", persona)), "confirmada")
    with datos.sesion(personas["entregador_a3"]) as s, pytest.raises(Prohibido):
        entregas.cambiar_estado(s, UUID(ids.entrega("a2", "z1-07")), "confirmada")


def test_cancelar_anula_la_entrega_con_motivo_y_la_congela(personas, ids):
    visto = capturar()
    entrega = UUID(ids.entrega("a2", "z1-09"))
    with datos.sesion(personas["entidad_a"]) as s:
        cancelada = entregas.cambiar_estado(s, entrega, "cancelada")
        assert cancelada["anulado_motivo"].startswith("cancelada:") and cancelada["anulado_por"] == str(personas["entidad_a"].usuario_id)
        assert entrega.hex not in {f["id"].replace("-", "") for f in entregas.listar_entregas(s, jornada_id=ids.j("a2"))}
        with pytest.raises(Conflicto):
            entregas.cambiar_estado(s, entrega, "asignada")
    assert visto == [("programada", "cancelada")]


def test_confirmar_con_qr_es_la_unica_via_y_sube_el_puntaje_de_ese_apoyo(personas, ids):
    visto = capturar()
    entrega = UUID(ids.entrega("a2", "z1-07"))  # en camino, de Tres; la persona es z1-07
    with datos.sesion(personas["entidad_a"]) as s:
        antes = p_de(s, ids, "z1-07", "a", "kit de recuperación")["probabilidad"]
        qr = identidad.qr_vigente(s, UUID(ids.b("z1-07")))
    with datos.sesion(personas["entregador_a3"]) as s:
        confirmada = entregas.confirmar_con_qr(s, entrega, qr, clave_idempotencia="clave-1")
        assert confirmada["estado"] == "confirmada"
        # La misma petición repetida por la red devuelve el resultado de la primera, sin otro evento.
        assert entregas.confirmar_con_qr(s, entrega, qr, clave_idempotencia="clave-1") == confirmada
        historial = entregas.historial_de_entrega(s, entrega)
    assert [(h["estado_nuevo"], h.get("via")) for h in historial] == [("confirmada", "qr")]
    assert visto == [("en_camino", "confirmada")], "la segunda petición no produce un segundo evento"
    with datos.sesion(personas["entidad_a"]) as s:
        assert antes == 0.0
        assert p_de(s, ids, "z1-07", "a", "kit de recuperación")["probabilidad"] == pytest.approx(0.95)
        assert p_de(s, ids, "z1-07", "a3")["probabilidad"] == 0.0  # el kit de alimentos no cambia


def test_un_segundo_intento_con_otra_clave_o_sin_clave_se_rechaza(personas, ids):
    visto = capturar()
    entrega = UUID(ids.entrega("a2", "z1-07"))
    with datos.sesion(personas["entidad_a"]) as s:
        qr = identidad.qr_vigente(s, UUID(ids.b("z1-07")))
    with datos.sesion(personas["entregador_a3"]) as s:
        entregas.confirmar_con_qr(s, entrega, qr, clave_idempotencia="clave-1")
        with pytest.raises(Conflicto):
            entregas.confirmar_con_qr(s, entrega, qr, clave_idempotencia="otra-clave")
        with pytest.raises(Conflicto):
            entregas.confirmar_con_qr(s, entrega, qr)
        assert len(entregas.historial_de_entrega(s, entrega)) == 1
    assert visto == [("en_camino", "confirmada")]


def test_la_clave_de_idempotencia_es_de_una_entrega_y_no_se_guarda_si_falla(personas, ids):
    en_camino, otra = UUID(ids.entrega("a2", "z1-07")), UUID(ids.entrega("a2", "z1-08"))
    with datos.sesion(personas["entidad_a"]) as s:
        qr7 = identidad.qr_vigente(s, UUID(ids.b("z1-07")))
    with datos.sesion(personas["entregador_a3"]) as s:
        with pytest.raises(Conflicto, match="no corresponde"):  # CA-5: desconocido y ajeno, el mismo rechazo
            entregas.confirmar_con_qr(s, en_camino, "QRS-INVENTADO", clave_idempotencia="clave-1")
        confirmada = entregas.confirmar_con_qr(s, en_camino, qr7, clave_idempotencia="clave-1")  # el fallo no la quemó
        assert confirmada["estado"] == "confirmada"
    with datos.sesion(personas["entregador_a2"]) as s, pytest.raises(Conflicto):
        entregas.confirmar_con_qr(s, otra, qr7, clave_idempotencia="clave-1")  # la clave de otra entrega no vale aquí


def test_un_qr_ajeno_revocado_o_inventado_da_el_error_que_le_corresponde(personas, ids):
    entrega = UUID(ids.entrega("a2", "z1-07"))
    with datos.sesion(personas["entidad_a"]) as s:
        ajeno = identidad.qr_vigente(s, UUID(ids.b("z1-08")))
        propio = identidad.qr_vigente(s, UUID(ids.b("z1-07")))
        identidad.revocar_qr(s, UUID(ids.b("z1-07")), "perdido (FICTICIO)")
        nuevo = identidad.emitir_qr(s, UUID(ids.b("z1-06")))  # emitir invalida el anterior de otra persona
        viejo = identidad.qr_vigente(s, UUID(ids.b("z1-05")))
        identidad.emitir_qr(s, UUID(ids.b("z1-05")))
    with datos.sesion(personas["entregador_a3"]) as s:
        with pytest.raises(Conflicto, match="Este QR no corresponde a esta entrega."):
            entregas.confirmar_con_qr(s, entrega, ajeno)  # existe, pero es de otra persona
        with pytest.raises(Conflicto):
            entregas.confirmar_con_qr(s, entrega, nuevo)
        with pytest.raises(Prohibido, match="Este QR ya no es válido."):
            entregas.confirmar_con_qr(s, entrega, propio)  # revocado
        with pytest.raises(Prohibido):
            entregas.confirmar_con_qr(s, entrega, viejo)  # reemplazado por uno nuevo
        for inventado in ("QRS-INVENTADO", "", "qr-que-no-existe"):
            with pytest.raises(Conflicto, match="Este QR no corresponde a esta entrega."):  # CA-5: no revela si existió
                entregas.confirmar_con_qr(s, entrega, inventado)
    with datos.sesion(personas["entidad_a"]) as s:
        assert next(f for f in entregas.listar_entregas(s, jornada_id=ids.j("a2")) if f["id"] == str(entrega))["estado"] == "en_camino"


def test_si_el_beneficiario_no_acepta_la_entrega_queda_en_revision_y_no_confirmada(personas, ids):
    entrega = UUID(ids.entrega("a2", "z1-07"))
    with datos.sesion(personas["entidad_a"]) as s:
        qr = identidad.qr_vigente(s, UUID(ids.b("z1-07")))
    with datos.sesion(personas["entregador_a3"]) as s:
        fila = entregas.confirmar_con_qr(s, entrega, qr, aceptacion_beneficiario=False)
        assert fila["estado"] == "observada"
        assert entregas.historial_de_entrega(s, entrega)[-1]["estado_nuevo"] == "observada"
    with datos.sesion(personas["entidad_a"]) as s:  # una observada no suma al puntaje mientras se revisa
        assert p_de(s, ids, "z1-07", "a", "kit de recuperación")["probabilidad"] == 0.0


def test_confirmar_pide_que_la_entrega_vaya_en_camino_y_sea_de_quien_escanea(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        qr = identidad.qr_vigente(s, UUID(ids.b("z1-08")))
    with datos.sesion(personas["entregador_a2"]) as s:
        with pytest.raises(Conflicto):
            entregas.confirmar_con_qr(s, UUID(ids.entrega("a2", "z1-08")), qr)  # asignada: todavía no sale
    with datos.sesion(personas["entregador_a3"]) as s:
        with pytest.raises(NoEncontrado):
            entregas.confirmar_con_qr(s, UUID(ids.entrega("a2", "z1-08")), qr)  # es de Dos


# ------------------------------------------------ candidatos, inclusión y conteos

def test_los_candidatos_salen_ordenados_por_puntaje_y_nadie_queda_excluido(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        candidatos = entregas.candidatos_de_jornada(s, UUID(ids.j("a7")))
    # La jornada 7 ya incluye a las cinco personas con puntaje distinto; quedan las demás de CALI-003.
    quienes = {c["beneficiario_id"] for c in candidatos}
    assert {ids.b(f"z3-0{k}") for k in range(1, 7)} <= quienes
    assert not quienes & {ids.b(c) for c in ("z3-07", "z3-08", "z3-09", "z3-10", "z3-11")}
    puntajes = [c["probabilidad"] for c in candidatos]
    assert puntajes == sorted(puntajes)
    assert all(c["zona_codigo"] == "CALI-003" and c["negocio_ids"] for c in candidatos)


def test_los_candidatos_traen_a_quien_se_registro_por_su_cuenta(personas, ids):
    usuario = uuid4()
    juan = Claims(usuario, UUID(ids.org_a), "comerciante")
    with datos.sesion(juan) as s:
        creado = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="FICTICIO900", contacto={"telefono": "3000000900"},
            negocio={"nombre": "Local propio (FICTICIO)", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True, canal="chat")
    assert creado["zona_codigo"] == "CALI-001"
    with datos.sesion(personas["entidad_a"]) as s:
        jornada = entregas.crear_jornada(s, programa_id=UUID(ids.programa("a")), zona_codigo="CALI-001",
                                         nombre="Jornada nueva (FICTICIO)", fecha=__import__("datetime").date(2027, 1, 10))
        # Mientras la Alcaldía no tome el registro ciudadano, no es candidato: no lo ve.
        assert creado["beneficiario_id"] not in {c["beneficiario_id"] for c in entregas.candidatos_de_jornada(s, UUID(jornada["id"]))}
        identidad.tomar_registro(s, UUID(creado["beneficiario_id"]), "Figura en el censo de afectados de la Alcaldía (FICTICIO)")
        candidatos = entregas.candidatos_de_jornada(s, UUID(jornada["id"]))
    nuevo = next(c for c in candidatos if c["beneficiario_id"] == creado["beneficiario_id"])
    assert nuevo["probabilidad"] == 0.0 and candidatos[0]["probabilidad"] == 0.0
    assert [c["probabilidad"] for c in candidatos] == sorted(c["probabilidad"] for c in candidatos)
    # Quien tiene una entrega confirmada del mismo apoyo (z1-01) está más abajo de quien no tiene nada.
    assert next(c for c in candidatos if c["beneficiario_id"] == ids.b("z1-01"))["probabilidad"] == pytest.approx(0.95)


def test_incluir_en_la_jornada_crea_entregas_programadas_y_repetir_no_duplica(personas, ids):
    visto = capturar()
    with datos.sesion(personas["entidad_a"]) as s:
        jornada = entregas.crear_jornada(s, programa_id=UUID(ids.programa("a")), zona_codigo="CALI-001",
                                         nombre="Jornada nueva (FICTICIO)", fecha=__import__("datetime").date(2027, 1, 10))
        quienes = [UUID(ids.b("z1-01")), UUID(ids.juan)]
        creadas = entregas.incluir_en_jornada(s, UUID(jornada["id"]), quienes)
        assert [(e["beneficiario_id"], e["estado"], e["jornada_id"]) for e in creadas] == [(str(b), "programada", jornada["id"]) for b in quienes]
        assert entregas.incluir_en_jornada(s, UUID(jornada["id"]), quienes) == creadas
        assert len(entregas.listar_entregas(s, jornada_id=jornada["id"])) == 2
        assert [c["beneficiario_id"] for c in entregas.candidatos_de_jornada(s, UUID(jornada["id"]))] and not (
            {str(b) for b in quienes} & {c["beneficiario_id"] for c in entregas.candidatos_de_jornada(s, UUID(jornada["id"]))})
        # Con ellas ya se puede asignar entregador.
        asignada = entregas.asignar_entregador(s, UUID(creadas[0]["id"]), UUID(ids.entregador_de("a2")))
        assert asignada["estado"] == "asignada"
    assert visto == [(None, "programada"), (None, "programada"), ("programada", "asignada")]


def test_incluir_valida_la_jornada_y_los_beneficiarios_y_es_de_la_entidad(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        with pytest.raises(NoEncontrado):
            entregas.incluir_en_jornada(s, UUID(ids.j("b1")), [UUID(ids.juan)])  # jornada de otra organización
        with pytest.raises(NoEncontrado):  # un beneficiario ajeno: no entra nadie
            entregas.incluir_en_jornada(s, UUID(ids.j("a7")), [UUID(ids.b("z3-01")), UUID(ids.pedro)])
        assert len(entregas.listar_entregas(s, jornada_id=ids.j("a7"))) == 5
    for quien in ("entregador_a", "comerciante_a"):
        with datos.sesion(personas[quien]) as s:
            with pytest.raises(Prohibido):
                entregas.incluir_en_jornada(s, UUID(ids.j("a7")), [UUID(ids.juan)])
            with pytest.raises(Prohibido):
                entregas.candidatos_de_jornada(s, UUID(ids.j("a7")))


def test_los_conteos_de_confirmadas_por_zona_cuentan_personas_y_solo_las_confirmadas(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        assert entregas.conteos_confirmadas_por_zona(s) == {
            "CALI-001": {"entregas": 5, "personas": 5}, "CALI-002": {"entregas": 7, "personas": 7},
            "CALI-003": {"entregas": 6, "personas": 6}, "CALI-004": {"entregas": 3, "personas": 3},
            "CALI-005": {"entregas": 2, "personas": 2},
        }
    with datos.sesion(personas["entidad_b"]) as s:
        assert entregas.conteos_confirmadas_por_zona(s) == {"CALI-003": {"entregas": 2, "personas": 2}}  # la reportada no suma
    with datos.sesion(personas["entregador_a"]) as s:
        assert entregas.conteos_confirmadas_por_zona(s) == {}
