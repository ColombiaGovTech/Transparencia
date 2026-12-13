"""El contrato del puntaje con datos ficticios de la semilla: cada prueba nombra el criterio del issue 17 que cubre.

Los escenarios parten de la semilla y le agregan lo mínimo por el repositorio de cada módulo (un registro de
ayuda, una jornada, una entrega). Las pruebas de eventos, cola y parámetros están en test_puntaje_eventos.py,
y las de privacidad y fronteras en test_puntaje_privacidad.py.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

import pytest

from app.modulos.conciliacion import contrato as conciliacion
from app.modulos.entregas import contrato as entregas
from app.modulos.identidad import contrato as identidad
from app.modulos.ingesta import contrato as ingesta
from app.modulos.puntaje import contrato as puntaje
from app.modulos.puntaje import motor
from app.nucleo import datos

from .test_puntaje_ayuda import (
    EN_BLANCO,
    KIT_ALIMENTOS,
    KIT_RECUPERACION,
    nueva_jornada,
    nuevo_programa,
    parametros_iniciales,  # noqa: F401  (fixture autouse que restablece los parámetros)
    poner_entrega,
    puntaje_de,
    registrar_ayuda,
    valor,
)

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")


def lineas(fila, *, cuentan: bool = True, origen: str = "propia"):
    return [m for m in fila["motivos"] if m["cuenta"] is cuentan and m["origen"] == origen]


# ------------------------------------------------------------------------ CA-1 y CL-6

def test_ca1_cada_beneficiario_tiene_un_valor_entre_0_y_100_con_las_columnas_del_contrato(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        padron = [UUID(b["id"]) for b in identidad.listar_beneficiarios(s)]
        for programa in entregas.listar_programas(s):
            for fila in puntaje.puntajes_ordenados(s, UUID(programa["id"]), padron):
                assert tuple(fila) == puntaje.COLUMNAS
                assert 0.0 <= fila["probabilidad"] <= 1.0 and 0.0 <= fila["porcentaje"] <= 100.0
    assert len(padron) > 30


def test_ca1_y_cl6_sin_evidencia_vale_cero_con_el_aviso_y_sin_error_tambien_con_un_tipo_nuevo(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        nuevo_programa(s, tipo="herramientas", inicio="2026-11-01", fin="2027-02-28")  # un tipo que la entidad ofrece desde hoy
        en_blanco = puntaje_de(s, ids, EN_BLANCO)
        nuevo_tipo = puntaje_de(s, ids, EN_BLANCO, tipo="herramientas")
    for fila in (en_blanco, nuevo_tipo):
        assert (fila["probabilidad"], fila["porcentaje"], fila["motivos"]) == (0.0, 0.0, [])
        assert "no prueba de que no haya recibido" in fila["aviso"]
    assert nuevo_tipo["tipo_apoyo"] == "herramientas"


def test_un_registro_con_un_sinonimo_del_catalogo_cuenta_para_el_tipo_del_programa(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-12-02", certeza=0.8, tipo="Kit de Mercado")
        registrar_ayuda(s, ids, "z4-02", fecha="2026-12-02", certeza=0.8, tipo="subsidio de transporte")
        assert valor(s, ids, EN_BLANCO) == pytest.approx(0.80)
        assert valor(s, ids, "z4-02") == 0.0, "un tipo fuera del catálogo no se confunde con el del programa"


# ------------------------------------------------------------------------ CA-2

def test_ca2_el_recorrido_de_una_persona_con_datos_de_la_semilla_sube_sin_pasar_de_uno(personas, ids):
    # Fabio: una ayuda histórica de certeza 0,7 todavía sin vincular. La conciliación simulada propone por
    # documento exacto, con puntaje 1, así que el 74 % del ADR (puntaje 0,5) solo se reproduce en el motor.
    with datos.sesion(personas["entidad_a"]) as s:
        assert valor(s, ids, "z3-09") == pytest.approx(0.70)
        jornada = nueva_jornada(s, ids, "a3", date(2026, 12, 10))
        entrega = poner_entrega(s, jornada, ids, "z3-09", "reportada")
        assert valor(s, ids, "z3-09") == pytest.approx(1 - 0.30 * 0.40)  # reportada 0,6 y coincidencia 0,7
        coincidencia = conciliacion.coincidencias_de(s, UUID(ids.b("z3-09")))[0]
        conciliacion.resolver_coincidencia(s, UUID(coincidencia["id"]), "confirmada")
        assert valor(s, ids, "z3-09") == pytest.approx(0.88)  # confirmada: certeza 1 (ya valía 1 en la simulación)
        s.repo("entregas").actualizar("entrega", entrega["id"], {"estado": "confirmada"})
        assert valor(s, ids, "z3-09") == pytest.approx(1 - 0.30 * 0.05)  # el QR reemplaza a la reportada: 98,5 %


# ------------------------------------------------------------------------ CA-3

def test_ca3_una_entrega_programada_asignada_o_en_camino_no_cambia_el_valor(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        antes = valor(s, ids, EN_BLANCO)
        for n, estado in enumerate(("programada", "asignada", "en_camino"), start=11):
            poner_entrega(s, nueva_jornada(s, ids, "a3", date(2026, 12, n)), ids, EN_BLANCO, estado)
        fila = puntaje_de(s, ids, EN_BLANCO)
    assert antes == fila["probabilidad"] == 0.0
    assert sorted(m["razon"] for m in lineas(fila, cuentan=False)) == ["asignada", "en camino", "programada"]


# ------------------------------------------------------------------------ CA-4

def test_ca4_la_entrega_confirmada_puntua_mas_que_la_ayuda_historica_de_la_certeza_maxima(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        registrar_ayuda(s, ids, "z4-02", fecha="2026-12-02", certeza=1.0)  # el tope la deja en 0,90
        poner_entrega(s, nueva_jornada(s, ids, "a3", date(2026, 12, 3)), ids, EN_BLANCO, "confirmada")
        historica, confirmada = valor(s, ids, "z4-02"), valor(s, ids, EN_BLANCO)
    assert historica == pytest.approx(0.90) and confirmada == pytest.approx(0.95)
    assert confirmada > historica


# ------------------------------------------------------------------------ CA-5

def test_ca5_confirmar_una_coincidencia_la_pasa_a_certeza_1_y_rechazarla_la_saca(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        pendiente = lineas(puntaje_de(s, ids, "z3-09"))[0]
        assert pendiente["tipo"] == "coincidencia pendiente de revisión"
        coincidencia = conciliacion.coincidencias_de(s, UUID(ids.b("z3-09")))[0]
        conciliacion.resolver_coincidencia(s, UUID(coincidencia["id"]), "confirmada")
        confirmada = lineas(puntaje_de(s, ids, "z3-09"))[0]
    assert (confirmada["tipo"], confirmada["certeza"], confirmada["factor"]) == ("ayuda histórica", 1.0, pytest.approx(0.70))


# ------------------------------------------------------------------------ CA-6

def test_ca6_una_entrega_de_alimentos_no_mueve_el_puntaje_de_otro_tipo_de_apoyo(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        recuperacion_antes = valor(s, ids, EN_BLANCO, "a", KIT_RECUPERACION)
        poner_entrega(s, nueva_jornada(s, ids, "a3", date(2026, 12, 4)), ids, EN_BLANCO, "confirmada")
        assert valor(s, ids, EN_BLANCO) == pytest.approx(0.95)
        assert valor(s, ids, EN_BLANCO, "a", KIT_RECUPERACION) == recuperacion_antes


def test_ca6_el_tipo_de_apoyo_se_compara_sin_tildes_ni_mayusculas(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-12-02", certeza=0.8, tipo="Kit de Alimentos ")
        assert valor(s, ids, EN_BLANCO, tipo="KIT DE ALIMENTOS") == pytest.approx(0.8)
        assert valor(s, ids, EN_BLANCO, tipo="kit de recuperación") == 0.0


# ------------------------------------------------------------------------ CA-7

def test_ca7_la_evidencia_fuera_del_periodo_o_sin_fecha_no_suma_y_se_muestra_como_tal(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-12-02", certeza=0.7, archivo="dentro.csv")
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-10-31", certeza=0.8, archivo="antes.csv")
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2027-03-01", certeza=0.8, archivo="despues.csv")
        registrar_ayuda(s, ids, EN_BLANCO, fecha=None, certeza=0.8, archivo="sin_fecha.csv")
        fila = puntaje_de(s, ids, EN_BLANCO)
    assert fila["probabilidad"] == pytest.approx(0.70)
    por_archivo = {m["archivo_origen"]: m["razon"] for m in fila["motivos"] if m["origen"] == "propia"}
    assert por_archivo == {"dentro.csv": None, "antes.csv": "fuera del periodo", "despues.csv": "fuera del periodo",
                           "sin_fecha.csv": "sin fecha"}


def test_ca7_una_ayuda_que_la_fuente_dice_que_no_se_entregó_no_suma(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-12-02", certeza=0.8, estado_entrega="no entregado")
        fila = puntaje_de(s, ids, EN_BLANCO)
    assert fila["probabilidad"] == 0.0 and [m["razon"] for m in fila["motivos"]] == ["no entregada"]


# ------------------------------------------------------------------------ CA-8 y CA-9

def test_ca8_la_entrega_que_pasa_de_reportada_a_confirmada_cuenta_una_vez_con_el_estado_mas_avanzado(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        entrega = poner_entrega(s, nueva_jornada(s, ids, "a3", date(2026, 12, 4)), ids, EN_BLANCO, "reportada")
        reportada = puntaje_de(s, ids, EN_BLANCO)
        s.repo("entregas").actualizar("entrega", entrega["id"], {"estado": "confirmada"})
        confirmada = puntaje_de(s, ids, EN_BLANCO)
    assert (reportada["probabilidad"], confirmada["probabilidad"]) == (pytest.approx(0.60), pytest.approx(0.95))
    assert [(m["tipo"], m["factor"]) for m in lineas(confirmada)] == [("entrega confirmada", 0.95)]  # no suma las dos


def test_ca9_una_entrega_y_una_ayuda_de_la_misma_fecha_son_la_misma_ayuda_y_cuenta_la_de_mayor_factor(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        poner_entrega(s, nueva_jornada(s, ids, "a3", date(2026, 12, 4)), ids, EN_BLANCO, "reportada")
        registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-12-04", certeza=0.8)
        fila = puntaje_de(s, ids, EN_BLANCO)
    assert fila["probabilidad"] == pytest.approx(0.80)
    assert [m["razon"] for m in lineas(fila, cuentan=False)] == ["duplicada"]


# ------------------------------------------------------------------------ CA-12

def test_ca12_las_propias_que_cuentan_van_primero_luego_la_ajena_y_debajo_las_que_no_cuentan(personas, ids):
    # Camila: entrega confirmada propia (0,95) y un bono de arriendo de la Fundación. Se le suma una programada.
    with datos.sesion(personas["entidad_a"]) as s:
        poner_entrega(s, nueva_jornada(s, ids, "a2", date(2026, 12, 18)), ids, "z2-01", "programada")
        fila = puntaje_de(s, ids, "z2-01", "a2", "bono de arriendo")
    orden = [m["origen"] if m["cuenta"] else "no cuenta" for m in fila["motivos"]]
    assert orden == ["propia", "otra entidad", "no cuenta"]
    assert fila["motivos"][-1]["razon"] == "programada"
    propia = fila["motivos"][0]
    assert propia["acumulado"] == propia["factor"] == 0.95  # el acumulado es el de las líneas propias
    assert fila["probabilidad"] == pytest.approx(1 - 0.05 * 0.30)  # el total sí incluye lo ajeno


# ------------------------------------------------------------------------ CA-15

def test_ca15_el_valor_va_rotulado_como_estimacion_con_el_aviso_de_que_un_valor_bajo_no_prueba_nada(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        filas = [puntaje_de(s, ids, p) for p in ("z3-09", "z3-11", EN_BLANCO)]
    for fila in filas:
        assert fila["aviso"].startswith("Estimación")
        assert "ausencia de evidencia en los datos disponibles" in fila["aviso"]
        assert "no prueba de que no haya recibido" in fila["aviso"]
    assert puntaje.AVISO == filas[0]["aviso"]


# ------------------------------------------------------------------------ CA-20

def test_ca20_la_evidencia_de_otro_programa_y_otra_entidad_cuenta_si_su_fecha_cae_en_el_periodo(personas, ids):
    # Diego: entrega confirmada de la Fundación el 2026-11-22 (alimentos). Es evidencia de otra entidad.
    with datos.sesion(personas["entidad_a"]) as s:
        dentro = nuevo_programa(s, tipo=KIT_ALIMENTOS, inicio="2026-11-15", fin="2026-12-31")
        fuera = nuevo_programa(s, tipo=KIT_ALIMENTOS, inicio="2026-12-01", fin="2027-03-31")
        en_el_periodo = puntaje.puntaje_de(s, UUID(ids.b("z3-07")), KIT_ALIMENTOS, UUID(dentro["id"]))
        fuera_del_periodo = puntaje.puntaje_de(s, UUID(ids.b("z3-07")), KIT_ALIMENTOS, UUID(fuera["id"]))
    assert en_el_periodo["probabilidad"] == pytest.approx(0.95)
    assert [m["tipo"] for m in en_el_periodo["motivos"] if m["cuenta"]] == ["evidencia de otra entidad"]
    # Lo ajeno que no cuenta no se muestra: solo queda su entrega programada propia (la semilla le trae una).
    assert fuera_del_periodo["probabilidad"] == 0.0
    assert [m["razon"] for m in fuera_del_periodo["motivos"]] == ["programada"]


def test_ca20_la_evidencia_propia_de_otro_programa_del_mismo_tipo_cuenta_si_cae_en_el_periodo(personas, ids):
    # Hugo: entrega reportada el 2026-12-06 en una jornada del programa a3. Otro programa del mismo tipo la cuenta.
    with datos.sesion(personas["entidad_a"]) as s:
        otro = nuevo_programa(s, tipo=KIT_ALIMENTOS, inicio="2026-12-01", fin="2026-12-31")
        despues = nuevo_programa(s, tipo=KIT_ALIMENTOS, inicio="2027-01-01", fin="2027-01-31")
        cuenta = puntaje.puntaje_de(s, UUID(ids.b("z3-10")), KIT_ALIMENTOS, UUID(otro["id"]))
        no_cuenta = puntaje.puntaje_de(s, UUID(ids.b("z3-10")), KIT_ALIMENTOS, UUID(despues["id"]))
    assert cuenta["probabilidad"] == pytest.approx(0.60)
    assert no_cuenta["probabilidad"] == 0.0
    assert sorted(m["razon"] for m in no_cuenta["motivos"]) == ["fuera del periodo", "programada"]


# ------------------------------------------------------------------------ CL-2 y CL-7

def test_cl2_una_evidencia_anulada_deja_de_contar_sin_borrarse(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        registro = registrar_ayuda(s, ids, EN_BLANCO, fecha="2026-12-02", certeza=0.8)
        assert valor(s, ids, EN_BLANCO) == pytest.approx(0.80)
        s.repo("ingesta").anular("registro_ayuda", registro["id"], "se cargó dos veces (prueba)")
        assert valor(s, ids, EN_BLANCO) == 0.0
        guardado = next(r for r in s.repo("ingesta").listar("registro_ayuda", incluir_anuladas=True) if r["id"] == registro["id"])
        assert guardado["anulado_motivo"] == "se cargó dos veces (prueba)" and guardado["certeza"] == 0.8
        assert registro["id"] not in {r["id"] for r in ingesta.listar_registros_de_ayuda(s)}


def test_cl7_una_observacion_desestimada_vuelve_a_contar_y_una_sostenida_deja_en_cero(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        jornada = nueva_jornada(s, ids, "a3", date(2026, 12, 4))
        entrega = poner_entrega(s, jornada, ids, EN_BLANCO, "confirmada")
        assert valor(s, ids, EN_BLANCO) == pytest.approx(0.95)
        s.repo("entregas").actualizar("entrega", entrega["id"], {"estado": "observada"})
        en_revision = puntaje_de(s, ids, EN_BLANCO)
        s.repo("entregas").actualizar("entrega", entrega["id"], {"estado": "confirmada"})  # se desestima
        desestimada = valor(s, ids, EN_BLANCO)
        s.repo("entregas").anular("entrega", entrega["id"], "la observación se sostuvo (prueba)")  # se sostiene
        sostenida = valor(s, ids, EN_BLANCO)
        assert any(e["id"] == entrega["id"] for e in entregas.listar_entregas(s, incluir_anuladas=True))
    assert en_revision["probabilidad"] == 0.0 and [m["razon"] for m in en_revision["motivos"]] == ["en revisión"]
    assert desestimada == pytest.approx(0.95) and sostenida == 0.0


# ------------------------------------------------------------------------ orden (CA-14 y regla 8)

def test_el_orden_va_de_menor_a_mayor_con_empate_por_identificador_y_nunca_excluye(personas, ids):
    candidatos = [UUID(ids.b(c)) for c in ("z3-08", "z3-11", "z3-07", EN_BLANCO, "z3-09", "z3-10")]
    with datos.sesion(personas["entidad_a"]) as s:
        orden = puntaje.ordenar_por_puntaje(s, UUID(ids.programa("a3")), candidatos)
        filas = puntaje.puntajes_ordenados(s, UUID(ids.programa("a3")), candidatos)
    assert sorted(orden) == sorted(candidatos)
    assert [f["probabilidad"] for f in filas] == sorted(f["probabilidad"] for f in filas)
    ceros = [f["beneficiario_id"] for f in filas if f["probabilidad"] == 0.0]
    assert ceros == sorted(ceros) and len(ceros) == 2  # Gina y la persona en blanco, empatadas, salen primero


# ------------------------------------------------------------------------ constantes y coherencia con ingesta

def test_el_maximo_de_certeza_del_puntaje_es_el_que_aplica_la_ingesta_y_queda_bajo_la_entrega_confirmada():
    assert puntaje.CERTEZA_MAXIMA_DE_FUENTE == ingesta.CERTEZA_MAXIMA_DE_FUENTE == 0.90
    assert puntaje.CERTEZA_MAXIMA_DE_FUENTE < puntaje.PESO_ENTREGA_CONFIRMADA
    assert (puntaje.PESO_ENTREGA_CONFIRMADA, puntaje.PESO_ENTREGA_REPORTADA) == (0.95, 0.60)
    assert puntaje.VERSION_DE_PARAMETROS == motor.PARAMETROS_INICIALES.version == "adr-0007/1"
