"""Recálculo por eventos, historial, cola del trabajador y cambio de parámetros del puntaje (issue 17).

Cada prueba nombra el criterio que cubre. El historial es el de memoria que usa el módulo mientras no existe
su tabla; cada prueba arranca con uno vacío porque el almacén de datos se reinicia entre pruebas.
"""

from __future__ import annotations

import copy
import itertools
from datetime import date
from uuid import UUID, uuid4

import pytest

from app.modulos import puntaje as paquete
from app.modulos.conciliacion import contrato as conciliacion
from app.modulos.entregas import contrato as entregas
from app.modulos.identidad import contrato as identidad
from app.modulos.ingesta import contrato as ingesta
from app.modulos.puntaje import calculo, historial, motor, parametros, trabajador
from app.modulos.puntaje import contrato as puntaje
from app.nucleo import datos, eventos
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import NoEncontrado, Prohibido, ValorInvalido
from app.nucleo.datos.semilla import DIR_SEMILLA

from .ayuda_qr import qr_real
from .test_puntaje_ayuda import (
    EN_BLANCO,
    KIT_ALIMENTOS,
    ZONA_EN_BLANCO,
    nueva_jornada,
    parametros_iniciales,  # noqa: F401  (fixture autouse que restablece los parámetros)
    nuevo_programa,
    poner_entrega,
    puntaje_de,
    registrar_ayuda,
    valor,
)

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")


@pytest.fixture(autouse=True)
def suscrito(datos_reiniciados):
    """Lo que hace `main.py` al arrancar: el módulo se suscribe a los cuatro eventos."""
    paquete.iniciar()


def guardados(s, ids, persona: str, programa: str = "a3", tipo: str = KIT_ALIMENTOS) -> list[dict]:
    return puntaje.historial_de(s, UUID(ids.b(persona)), tipo, UUID(ids.programa(programa)))


def valores(filas: list[dict]) -> list[float]:
    return [f["probabilidad"] for f in filas]


# ------------------------------------------------------------------------ CA-10: el historial

def test_ca10_cada_recalculo_agrega_una_fila_y_la_anterior_se_conserva(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        assert guardados(s, ids, "z3-09") == []
        puntaje.recalcular(s, UUID(ids.b("z3-09")))
        primera = guardados(s, ids, "z3-09")
        puntaje.recalcular(s, UUID(ids.b("z3-09")))
        filas = guardados(s, ids, "z3-09")
    assert len(primera) == 1 and len(filas) == 2
    assert filas[0] == primera[0], "la fila anterior no cambia"
    assert filas[0]["id"] != filas[1]["id"] and valores(filas) == [pytest.approx(0.70)] * 2
    assert {"probabilidad", "porcentaje", "motivos", "parametros", "calculado_en", "causa"} <= set(filas[1])
    assert filas[1]["parametros"]["version"] == "adr-0007/1" and filas[1]["causa"] == "recálculo manual"
    assert filas[0]["calculado_en"] <= filas[1]["calculado_en"]


def test_ca10_la_fila_guarda_las_evidencias_que_cuentan_y_las_que_no_con_su_razon(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-12-02", certeza=0.7)
        registrar_ayuda(s, ids, EN_BLANCO, fecha=None, certeza=0.7, archivo="sin_fecha.csv")
        puntaje.recalcular(s, UUID(ids.b(EN_BLANCO)))
        (fila,) = guardados(s, ids, EN_BLANCO)
    assert fila["probabilidad"] == pytest.approx(0.70)
    assert [(m["cuenta"], m["razon"]) for m in fila["motivos"]] == [(True, None), (False, "sin fecha")]


def test_las_filas_guardadas_no_se_pueden_cambiar_desde_afuera(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        puntaje.recalcular(s, UUID(ids.b("z3-09")))
        (original,) = guardados(s, ids, "z3-09")
        copia = copy.deepcopy(original)
        original["probabilidad"] = 0.0
        original["motivos"].clear()
        assert guardados(s, ids, "z3-09") == [copia]


def test_el_historial_de_una_organizacion_no_lo_ve_otra(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        puntaje.recalcular(s, UUID(ids.b("z3-07")))
        assert len(guardados(s, ids, "z3-07")) == 1
    with datos.sesion(personas["entidad_b"]) as s:
        with pytest.raises(NoEncontrado):
            puntaje.historial_de(s, UUID(ids.b("z3-07")), KIT_ALIMENTOS, UUID(ids.programa("a3")))
    assert historial.calculos_de(ids.org_b, ids.b("z3-07")) == []


# ------------------------------------------------------------------------ CA-10: los cuatro eventos

def test_ca10_beneficiario_registrado_recalcula_a_esa_persona(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        nueva = identidad.crear_beneficiario(
            s, tipo_documento="CC", numero_documento="9990001234", contacto={"telefono": "3000000000"})
        filas = puntaje.historial_de(s, UUID(nueva["id"]), KIT_ALIMENTOS, UUID(ids.programa("a3")))
    assert [(f["probabilidad"], f["causa"]) for f in filas] == [(0.0, "beneficiario registrado")]


def test_ca10_cada_cambio_de_estado_de_una_entrega_recalcula_y_agrega_una_fila(personas, ids):
    codigo = qr_real(personas, ids.b(EN_BLANCO))
    with datos.sesion(personas["entidad_a"]) as s:
        jornada = nueva_jornada(s, ids, "a3", date(2026, 12, 14), zona=ZONA_EN_BLANCO)
        (entrega,) = entregas.incluir_en_jornada(s, UUID(jornada["id"]), [UUID(ids.b(EN_BLANCO))])
        entregas.asignar_entregador(s, UUID(entrega["id"]), UUID(ids.entregador_de("a")))
        entregas.cambiar_estado(s, UUID(entrega["id"]), "en_camino")
        entregas.cambiar_estado(s, UUID(entrega["id"]), "reportada")
    with datos.sesion(personas["entregador_a"]) as s:  # solo quien escanea confirma: el entregador de la entrega
        entregas.confirmar_con_qr(s, UUID(entrega["id"]), codigo)
    with datos.sesion(personas["entidad_a"]) as s:
        filas = guardados(s, ids, EN_BLANCO)
    assert valores(filas) == [0.0, 0.0, 0.0, pytest.approx(0.60), pytest.approx(0.95)]
    assert {f["causa"] for f in filas} == {"cambio de estado de una entrega"}


def test_ca10_resolver_una_coincidencia_recalcula_a_su_beneficiario(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        coincidencia = conciliacion.coincidencias_de(s, UUID(ids.b("z3-09")))[0]
        conciliacion.resolver_coincidencia(s, UUID(coincidencia["id"]), "rechazada")
        filas = guardados(s, ids, "z3-09")
        otros = [p for p in (ids.b("z3-08"), ids.b("z3-10")) if puntaje.historial_de(s, UUID(p), KIT_ALIMENTOS, UUID(ids.programa("a3")))]
    assert [(f["probabilidad"], f["causa"]) for f in filas] == [(0.0, "coincidencia resuelta")]
    assert otros == [], "nadie más se recalcula"


def test_ca10_una_importacion_guardada_solo_se_anota_y_el_trabajador_recalcula_a_los_afectados(personas, ids):
    # CL-5: la petición no calcula; deja una sola entrada en la cola y el trabajador la expande y la atiende.
    contenido = (DIR_SEMILLA / "archivos" / "alcaldia_historico_ficticio.csv").read_bytes()
    with datos.sesion(personas["entidad_a"]) as s:
        importacion = ingesta.importar_archivo(
            s, nombre_archivo="alcaldia_historico_ficticio.csv", contenido=contenido, certeza_fuente=0.8)
        assert [(p.clase, p.referencia) for p in historial.pendientes()] == [("importacion", str(importacion))]
        assert guardados(s, ids, "z1-02", "a", "kit de recuperación") == [], "la petición no calculó nada"
        expandir = trabajador.procesar_pendientes(maximo=1)
        assert expandir.recalculados == 0 and expandir.expandidos >= 2
        assert {p.clase for p in historial.pendientes()} == {"beneficiario"}
        recalcular = trabajador.procesar_pendientes()
        assert recalcular.recalculados == expandir.expandidos and historial.pendientes() == []
        filas = guardados(s, ids, "z1-02", "a", "kit de recuperación")
        ahora = valor(s, ids, "z1-02", "a", "kit de recuperación")
    assert [f["causa"] for f in filas] == ["importación guardada"]
    assert filas[0]["probabilidad"] == pytest.approx(ahora)
    assert ahora > 0


def test_cl5_si_buscar_al_dueno_de_la_coincidencia_es_pesado_la_peticion_solo_anota_y_el_trabajador_calcula(
    personas, ids, monkeypatch
):
    monkeypatch.setattr(trabajador, "LIMITE_EN_LINEA", 0)  # cualquier padrón con registros ya es "grande"
    with datos.sesion(personas["entidad_a"]) as s:
        coincidencia = conciliacion.coincidencias_de(s, UUID(ids.b("z3-09")))[0]
        conciliacion.resolver_coincidencia(s, UUID(coincidencia["id"]), "rechazada")
        assert [(p.clase, p.referencia) for p in historial.pendientes()] == [("coincidencia", coincidencia["id"])]
        assert guardados(s, ids, "z3-09") == [], "la petición no buscó al dueño ni calculó nada"
        assert trabajador.procesar_pendientes().recalculados == 1
        filas = guardados(s, ids, "z3-09")
    assert [(f["probabilidad"], f["causa"]) for f in filas] == [(0.0, "coincidencia resuelta")]


def test_cl5_el_manejador_de_una_importacion_no_lee_ni_calcula_nada(personas, ids):
    org = UUID(ids.org_a)
    with datos.sesion(personas["entidad_a"]) as s:
        eventos.publicar(eventos.ImportacionGuardada(importacion_id=uuid4(), organizacion_id=org), s)
    assert [p.clase for p in historial.pendientes()] == ["importacion"]
    assert historial.ultimos_calculos() == []


def test_la_misma_peticion_repetida_no_duplica_la_entrada_de_la_cola(personas, ids):
    evento = eventos.ImportacionGuardada(importacion_id=uuid4(), organizacion_id=UUID(ids.org_a))
    with datos.sesion(personas["entidad_a"]) as s:
        eventos.publicar(evento, s)
        eventos.publicar(evento, s)
    assert len(historial.pendientes()) == 1


# ------------------------------------------------------------------------ eventos de quien no es entidad

def test_el_evento_de_un_entregador_se_anota_y_el_trabajador_lo_atiende_ya_confirmada_la_transaccion(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        jornada = nueva_jornada(s, ids, "a3", date(2026, 12, 14))
        entrega = poner_entrega(s, jornada, ids, EN_BLANCO, "reportada")
        antes = len(guardados(s, ids, EN_BLANCO))
    evento = eventos.EntregaCambioEstado(
        entrega_id=UUID(entrega["id"]), organizacion_id=UUID(ids.org_a), estado_anterior="en_camino", estado_nuevo="reportada")
    with datos.sesion(personas["entregador_a"]) as s_entregador:
        eventos.publicar(evento, s_entregador)  # la sesión del entregador no calcula ni ve puntajes
    assert [(p.clase, p.referencia) for p in historial.pendientes()] == [("entrega", entrega["id"])]
    with datos.sesion(personas["entidad_a"]) as s:
        assert len(guardados(s, ids, EN_BLANCO)) == antes
        assert trabajador.procesar_pendientes().recalculados == 1
        filas = guardados(s, ids, EN_BLANCO)
    assert len(filas) == antes + 1 and filas[-1]["probabilidad"] == pytest.approx(0.60)


def test_un_fallo_del_puntaje_no_revierte_la_operacion_que_lo_origino_y_queda_en_la_cola(personas, ids, monkeypatch):
    def falla(*_args, **_kwargs):
        raise RuntimeError("falla de prueba")

    with datos.sesion(personas["entidad_a"]) as s:
        jornada = nueva_jornada(s, ids, "a3", date(2026, 12, 14), zona=ZONA_EN_BLANCO)
        with monkeypatch.context() as parche:
            parche.setattr(calculo, "recalcular_y_guardar", falla)
            (entrega,) = entregas.incluir_en_jornada(s, UUID(jornada["id"]), [UUID(ids.b(EN_BLANCO))])  # no lanza
        assert entrega["estado"] == "programada"
        assert [p.clase for p in historial.pendientes()] == ["entrega"]
        assert trabajador.procesar_pendientes().recalculados == 1  # ya sin la falla
        assert valores(guardados(s, ids, EN_BLANCO)) == [0.0]


def test_una_entrada_que_siempre_falla_se_reintenta_y_luego_se_descarta_sin_detener_a_las_demas(personas, ids):
    org = ids.org_a
    historial.encolar(historial.Pendiente(org, "beneficiario", str(uuid4()), "prueba"))  # nadie la ve
    historial.encolar(historial.Pendiente(org, "beneficiario", ids.b("z3-09"), "prueba"))
    primero = trabajador.procesar_pendientes()
    assert (primero.recalculados, primero.reintentados, primero.descartados) == (1, 1, 0)
    segundo = trabajador.procesar_pendientes()
    assert (segundo.reintentados, segundo.descartados) == (1, 0)
    tercero = trabajador.procesar_pendientes()
    assert (tercero.reintentados, tercero.descartados) == (0, 1)
    assert historial.pendientes() == []


def test_cada_pasada_del_trabajador_respeta_su_lote(personas, ids):
    for persona in ("z3-07", "z3-08", "z3-09"):
        historial.encolar(historial.Pendiente(ids.org_a, "beneficiario", ids.b(persona), "prueba"))
    assert trabajador.procesar_pendientes(maximo=2).recalculados == 2
    assert len(historial.pendientes()) == 1


# ------------------------------------------------------------------------ CA-11

def test_ca11_un_evento_repetido_o_fuera_de_orden_deja_el_mismo_valor(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        jornada = nueva_jornada(s, ids, "a3", date(2026, 12, 14))
        entrega = poner_entrega(s, jornada, ids, "z3-09", "confirmada")
        coincidencia = conciliacion.coincidencias_de(s, UUID(ids.b("z3-09")))[0]
        conciliacion.resolver_coincidencia(s, UUID(coincidencia["id"]), "confirmada")
        esperado = valor(s, ids, "z3-09")
        org = UUID(ids.org_a)
        llegadas = [
            eventos.BeneficiarioRegistrado(beneficiario_id=UUID(ids.b("z3-09")), organizacion_id=org),
            eventos.CoincidenciaResuelta(coincidencia_id=UUID(coincidencia["id"]), organizacion_id=org, resolucion="confirmada"),
            eventos.EntregaCambioEstado(entrega_id=UUID(entrega["id"]), organizacion_id=org, estado_anterior=None, estado_nuevo="programada"),
            eventos.EntregaCambioEstado(entrega_id=UUID(entrega["id"]), organizacion_id=org, estado_anterior="reportada", estado_nuevo="confirmada"),
        ]
        for orden in itertools.islice(itertools.permutations([*llegadas, *llegadas]), 0, None, 3607):
            for evento in orden:
                eventos.publicar(evento, s)
            ultima = guardados(s, ids, "z3-09")[-1]
            assert ultima["probabilidad"] == pytest.approx(esperado)
            assert valor(s, ids, "z3-09") == pytest.approx(esperado)
        assert len(guardados(s, ids, "z3-09")) > 4  # cada llegada agregó su fila; el valor nunca cambió


# ------------------------------------------------------------------------ CA-16 y CL-3

def test_ca16_un_cambio_de_pesos_encola_los_recalculos_y_cada_fila_muestra_su_version(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        poner_entrega(s, nueva_jornada(s, ids, "a3", date(2026, 12, 14)), ids, EN_BLANCO, "reportada")
        puntaje.recalcular(s, UUID(ids.b(EN_BLANCO)))
        nuevos = parametros.configurar(peso_entrega_reportada=0.50)
        assert nuevos.version == "adr-0007/2"
        # El cambio solo encola: mientras el trabajador no termina, la fila guardada dice con qué versión se calculó.
        assert [(p.clase, p.referencia, p.causa) for p in historial.pendientes()] == [
            ("beneficiario", ids.b(EN_BLANCO), "cambio de parámetros")]
        assert [f["parametros"]["version"] for f in guardados(s, ids, EN_BLANCO)] == ["adr-0007/1"]
        assert valores(guardados(s, ids, EN_BLANCO)) == [pytest.approx(0.60)]
        assert puntaje_de(s, ids, EN_BLANCO)["parametros"]["version"] == "adr-0007/2"  # lo que se calcula ahora usa lo nuevo
        trabajador.procesar_pendientes()
        filas = guardados(s, ids, EN_BLANCO)
    assert [f["parametros"]["version"] for f in filas] == ["adr-0007/1", "adr-0007/2"]
    assert valores(filas) == [pytest.approx(0.60), pytest.approx(0.50)]
    assert filas[1]["parametros"]["peso_entrega_reportada"] == 0.50
    assert historial.pendientes() == []


def test_ca16_un_cambio_que_no_cambia_nada_no_sube_la_version_ni_encola(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        puntaje.recalcular(s, UUID(ids.b(EN_BLANCO)))
    igual = parametros.configurar(peso_entrega_reportada=motor.PESO_ENTREGA_REPORTADA)
    assert igual.version == "adr-0007/1" and historial.pendientes() == []


@pytest.mark.parametrize("cambio", [
    {"peso_entrega_reportada": 1.5}, {"peso_entrega_confirmada": -0.2}, {"certeza_maxima_de_fuente": 2},
    {"certeza_maxima_de_fuente": 0.96},
])
def test_cl3_un_valor_fuera_de_rango_se_rechaza_y_no_cambia_ni_encola_nada(personas, ids, cambio):
    with datos.sesion(personas["entidad_a"]) as s:
        puntaje.recalcular(s, UUID(ids.b(EN_BLANCO)))
    with pytest.raises(ValorInvalido):
        parametros.configurar(**cambio)
    assert parametros.vigentes() == motor.PARAMETROS_INICIALES and historial.pendientes() == []


def test_cl3_un_parametro_que_no_existe_es_un_error_y_no_se_ignora():
    with pytest.raises(TypeError, match="desconocido"):
        parametros.configurar(peso_inventado=0.5)


def test_ca16_el_peso_nuevo_decide_el_orden_de_la_lista(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        poner_entrega(s, nueva_jornada(s, ids, "a3", date(2026, 12, 14)), ids, EN_BLANCO, "reportada")
        registrar_ayuda(s, ids, "z4-02", fecha="2026-12-02", certeza=0.55)
        candidatos = [UUID(ids.b(EN_BLANCO)), UUID(ids.b("z4-02"))]
        antes = puntaje.ordenar_por_puntaje(s, UUID(ids.programa("a3")), candidatos)
        parametros.configurar(peso_entrega_reportada=0.50)
        despues = puntaje.ordenar_por_puntaje(s, UUID(ids.programa("a3")), candidatos)
    assert antes == [candidatos[1], candidatos[0]] and despues == candidatos  # 0,55 contra 0,60 y contra 0,50


# ------------------------------------------------------------------------ periodo de un programa

def test_un_cambio_de_periodo_encola_los_puntajes_del_programa_y_el_trabajador_los_recalcula(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-12-02", certeza=0.8)
        puntaje.recalcular(s, UUID(ids.b(EN_BLANCO)))
        assert valores(guardados(s, ids, EN_BLANCO)) == [pytest.approx(0.80)]
        s.repo("entregas").actualizar("programa", ids.programa("a3"), {"periodo_inicio": "2026-12-05"})
        assert puntaje.encolar_recalculo_de_programa(s, UUID(ids.programa("a3"))) == 1
        assert puntaje.encolar_recalculo_de_programa(s, UUID(ids.programa("a3"))) == 0  # ya estaba anotado
        trabajador.procesar_pendientes(maximo=1)
        trabajador.procesar_pendientes()
        nuevas = guardados(s, ids, EN_BLANCO)  # del periodo nuevo
        todas = historial.calculos_de(ids.org_a, ids.b(EN_BLANCO))
    assert valores(nuevas) == [0.0] and [m["razon"] for m in nuevas[0]["motivos"]] == ["fuera del periodo"]
    assert len(todas) >= 2 and todas[0].probabilidad == pytest.approx(0.80), "la fila del periodo anterior se conserva"


def test_dos_programas_con_el_mismo_tipo_y_periodo_comparten_el_puntaje_y_el_cambio_de_cualquiera_lo_recalcula(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        otro = nuevo_programa(s, tipo=KIT_ALIMENTOS, inicio="2026-11-01", fin="2027-02-28", nombre="Mercado de refuerzo (FICTICIO)")
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-12-02", certeza=0.8)
        puntaje.recalcular(s, UUID(ids.b(EN_BLANCO)))
        (guardado,) = [c for c in historial.calculos_de(ids.org_a, ids.b(EN_BLANCO)) if c.tipo_apoyo == KIT_ALIMENTOS]
        # Las dos filas son un solo puntaje y queda guardado con el primero; cambia el periodo del otro.
        segundo = otro["id"] if guardado.programa_id != otro["id"] else ids.programa("a3")
        assert segundo != guardado.programa_id
        s.repo("entregas").actualizar("programa", segundo, {"periodo_fin": "2027-03-31"})
        assert puntaje.encolar_recalculo_de_programa(s, UUID(segundo)) == 1
        assert trabajador.procesar_pendientes(maximo=1).expandidos == 1, "el programa que no quedó guardado también encuentra a la persona"
        trabajador.procesar_pendientes()
        periodos = {(c.periodo_inicio, c.periodo_fin) for c in historial.calculos_de(ids.org_a, ids.b(EN_BLANCO)) if c.tipo_apoyo == KIT_ALIMENTOS}
    assert ("2026-11-01", "2027-03-31") in periodos and ("2026-11-01", "2027-02-28") in periodos


def test_el_trabajador_descarta_un_programa_que_ya_no_existe_para_la_sesion_sin_detener_la_cola(personas, ids):
    historial.encolar(historial.Pendiente(ids.org_a, "programa", str(uuid4()), "prueba"))
    historial.encolar(historial.Pendiente(ids.org_a, "beneficiario", ids.b("z3-09"), "prueba"))
    primero = trabajador.procesar_pendientes()
    assert (primero.recalculados, primero.reintentados) == (1, 1)


# ------------------------------------------------------------------------ permisos de lo que escribe

def test_recalcular_escribe_y_por_eso_lo_hace_quien_opera_la_entidad_no_la_consulta(personas, ids):
    consulta = Claims(uuid4(), personas["entidad_a"].organizacion_id, "consulta")
    with datos.sesion(consulta) as s:
        assert valor(s, ids, "z3-09") == pytest.approx(0.70)  # leer, puede
        assert guardados(s, ids, "z3-09") == []
        with pytest.raises(Prohibido):
            puntaje.recalcular(s, UUID(ids.b("z3-09")))
        with pytest.raises(Prohibido):
            puntaje.encolar_recalculo_de_programa(s, UUID(ids.programa("a3")))
    with datos.sesion(personas["admin_a"]) as s:
        puntaje.recalcular(s, UUID(ids.b("z3-09")))
        assert len(guardados(s, ids, "z3-09")) == 1
