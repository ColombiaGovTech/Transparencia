"""Motor del puntaje (ADR 0007): funciones puras, con evidencias ficticias y sin datos ni sesiones.

Cada prueba nombra el criterio del issue 17 que cubre. Los números del ejemplo hipotético del ADR salen
aquí exactos (60, 74, 88 y 98,5 %); en el contrato la conciliación simulada solo da coincidencias de
puntaje 1, así que el 74 % solo se reproduce en el motor.
"""

from __future__ import annotations

import ast
import itertools
import random
from datetime import date

import pytest

from app.modulos.puntaje import motor
from app.modulos.puntaje.motor import Evidencia, Parametros, Periodo
from app.nucleo.datos.protocolo import ValorInvalido

from .conftest import SRC

PERIODO = Periodo(date(2026, 11, 1), date(2027, 2, 28))


def dia(n: int) -> date:
    return date(2026, 12, n)


def entrega(estado: str, fecha: date | None = dia(5), clave: str | None = None) -> Evidencia:
    return Evidencia(clave or f"entrega:{estado}:{fecha}", motor.CLASE_ENTREGA, fecha, estado=estado)


def ayuda(certeza: float, fecha: date | None = dia(6), clave: str | None = None, **extra) -> Evidencia:
    return Evidencia(clave or f"registro:{certeza}:{fecha}", motor.CLASE_AYUDA, fecha, certeza_fuente=certeza, **extra)


def coincidencia(certeza: float, puntaje: float, banda: str = "muy alta", estado: str = "pendiente",
                 fecha: date | None = dia(7), clave: str | None = None) -> Evidencia:
    return Evidencia(clave or f"registro:coincidencia:{fecha}", motor.CLASE_COINCIDENCIA, fecha, estado=estado,
                     certeza_fuente=certeza, puntaje_coincidencia=puntaje, banda=banda)


def calcular(*evidencias: Evidencia, parametros: Parametros = motor.PARAMETROS_INICIALES, ajeno: float = 0.0):
    return motor.calcular_puntaje(list(evidencias), periodo=PERIODO, parametros=parametros, factor_ajeno=ajeno)


def cuentan(resultado) -> list[dict]:
    return [m for m in resultado.motivos if m["origen"] == "propia" and m["cuenta"]]


def no_cuentan(resultado) -> dict[str, dict]:
    return {m["razon"]: m for m in resultado.motivos if not m["cuenta"]}


# ------------------------------------------------------------------------ CA-1

def test_ca1_sin_evidencia_el_valor_es_cero_y_no_hay_motivos():
    r = calcular()
    assert (r.probabilidad, r.porcentaje, r.motivos) == (0.0, 0.0, [])


def test_ca1_el_valor_queda_entre_cero_y_cien_con_muchas_evidencias():
    dos = calcular(*(entrega("confirmada", date(2026, 12, d)) for d in range(1, 3)))
    assert 0 < dos.probabilidad < 1 and dos.porcentaje == 99.8
    # Con muchas evidencias el valor se acerca a 100 % y el redondeo a seis decimales lo toca, sin pasarlo.
    veintiocho = calcular(*(entrega("confirmada", date(2026, 12, d)) for d in range(1, 29)))
    assert dos.probabilidad < veintiocho.probabilidad <= 1 and veintiocho.porcentaje <= 100


# ------------------------------------------------------------------------ CA-2

def test_ca2_el_ejemplo_del_adr_paso_a_paso():
    reportada = entrega("reportada", dia(5), clave="entrega:X")
    pendiente = coincidencia(0.70, 0.50, fecha=dia(6), clave="registro:Y")
    confirmada_la_coincidencia = coincidencia(0.70, 0.50, estado="confirmada", fecha=dia(6), clave="registro:Y")
    confirmada_la_entrega = entrega("confirmada", dia(5), clave="entrega:X")

    paso1 = calcular(reportada)
    paso2 = calcular(reportada, pendiente)
    paso3 = calcular(reportada, confirmada_la_coincidencia)
    paso4 = calcular(confirmada_la_entrega, confirmada_la_coincidencia)  # el QR reemplaza a la reportada

    assert [p.porcentaje for p in (paso1, paso2, paso3, paso4)] == [60.0, 74.0, 88.0, 98.5]
    assert paso2.probabilidad == pytest.approx(1 - 0.40 * 0.65)
    assert paso4.probabilidad == pytest.approx(1 - 0.05 * 0.30)


def test_ca2_dos_entregas_distintas_una_reportada_y_otra_confirmada_dan_98():
    una_sola = calcular(entrega("reportada", dia(5)))
    las_dos = calcular(entrega("reportada", dia(5)), entrega("confirmada", dia(8)))
    assert (una_sola.porcentaje, las_dos.porcentaje) == (60.0, 98.0)
    assert las_dos.probabilidad == pytest.approx(1 - 0.05 * 0.4)


# ------------------------------------------------------------------------ CA-3 y CL-4

@pytest.mark.parametrize("estado,razon", [
    ("programada", "programada"), ("asignada", "asignada"), ("en_camino", "en camino"), ("observada", "en revisión"),
])
def test_ca3_y_cl4_una_entrega_programada_asignada_en_camino_u_observada_no_suma(estado, razon):
    base = calcular(entrega("reportada", dia(5)))
    con_otra = calcular(entrega("reportada", dia(5)), entrega(estado, dia(9)))
    assert con_otra.probabilidad == base.probabilidad
    assert razon in no_cuentan(con_otra)


def test_cl4_una_entrega_que_pasa_a_observada_deja_de_sumarse_mientras_se_revisa():
    antes = calcular(entrega("confirmada", dia(5), clave="entrega:X"))
    en_revision = calcular(entrega("observada", dia(5), clave="entrega:X"))
    assert (antes.porcentaje, en_revision.porcentaje) == (95.0, 0.0)
    assert list(no_cuentan(en_revision)) == ["en revisión"]


# ------------------------------------------------------------------------ CA-4

def test_ca4_una_entrega_confirmada_pesa_mas_que_una_ayuda_historica_de_la_certeza_maxima():
    historica = calcular(ayuda(1.0))  # la certeza de la fuente se topa en el máximo configurado
    confirmada = calcular(entrega("confirmada"))
    assert historica.probabilidad == pytest.approx(motor.CERTEZA_MAXIMA_DE_FUENTE)
    assert confirmada.probabilidad > historica.probabilidad


def test_ca4_la_certeza_de_la_fuente_se_topa_y_las_menores_pasan_tal_cual():
    assert calcular(ayuda(0.70)).probabilidad == pytest.approx(0.70)
    assert calcular(ayuda(0.90)).probabilidad == pytest.approx(0.90)
    assert calcular(ayuda(0.99)).probabilidad == pytest.approx(0.90)


# ------------------------------------------------------------------------ CA-5 y CA-19

def test_ca5_una_coincidencia_pendiente_cuenta_por_su_puntaje_la_confirmada_completa_y_la_rechazada_nada():
    pendiente = calcular(coincidencia(0.80, 0.50))
    confirmada = calcular(coincidencia(0.80, 0.50, estado="confirmada"))
    rechazada = calcular(coincidencia(0.80, 0.50, estado="rechazada"))
    assert pendiente.probabilidad == pytest.approx(0.80 * 0.50)
    assert confirmada.probabilidad == pytest.approx(0.80)  # certeza 1: el peso entero de la fuente
    assert rechazada.probabilidad == 0.0 and list(no_cuentan(rechazada)) == ["vínculo rechazado"]


@pytest.mark.parametrize("banda", ["muy alta", "media"])
def test_ca19_las_bandas_muy_alta_y_media_generan_evidencia_con_certeza_igual_al_puntaje(banda):
    linea = cuentan(calcular(coincidencia(0.70, 0.75, banda=banda)))[0]
    assert (linea["tipo"], linea["certeza"], linea["factor"]) == ("coincidencia pendiente de revisión", 0.75, pytest.approx(0.525))


def test_ca19_una_coincidencia_de_banda_baja_no_genera_evidencia_ni_cambia_el_valor():
    base = calcular(entrega("reportada"))
    con_baja = calcular(entrega("reportada"), coincidencia(0.70, 0.40, banda="baja"))
    assert con_baja.probabilidad == base.probabilidad
    assert list(no_cuentan(con_baja)) == ["banda baja"]


# ------------------------------------------------------------------------ CA-7

def test_ca7_la_evidencia_fuera_del_periodo_o_sin_fecha_no_suma_y_se_muestra_como_tal():
    r = calcular(entrega("confirmada", dia(5)), entrega("confirmada", date(2027, 3, 1)),
                 ayuda(0.8, date(2026, 10, 31)), ayuda(0.8, None, clave="registro:sin-fecha"))
    assert r.probabilidad == pytest.approx(0.95)
    por_razon = [m["razon"] for m in r.motivos if not m["cuenta"]]
    assert sorted(por_razon) == ["fuera del periodo", "fuera del periodo", "sin fecha"]
    assert all(m["factor"] == 0.0 for m in r.motivos if not m["cuenta"])


@pytest.mark.parametrize("fecha", [date(2026, 11, 1), date(2027, 2, 28)])
def test_ca7_los_dos_extremos_del_periodo_cuentan(fecha):
    assert calcular(entrega("confirmada", fecha)).probabilidad == pytest.approx(0.95)


# ------------------------------------------------------------------------ CA-8

def test_ca8_la_misma_entrega_reportada_y_confirmada_cuenta_una_vez_con_el_estado_mas_avanzado():
    r = calcular(entrega("reportada", dia(5), clave="entrega:X"), entrega("confirmada", dia(5), clave="entrega:X"))
    assert r.probabilidad == pytest.approx(0.95)
    assert [(m["tipo"], m["factor"]) for m in cuentan(r)] == [("entrega confirmada", 0.95)]
    assert list(no_cuentan(r)) == ["duplicada"]


# ------------------------------------------------------------------------ CA-9

def test_ca9_dos_registros_de_la_misma_ayuda_cuentan_solo_el_de_mayor_factor():
    r = calcular(ayuda(0.5, dia(10), clave="registro:a"), ayuda(0.8, dia(10), clave="registro:b"))
    assert r.probabilidad == pytest.approx(0.8)
    assert [m["factor"] for m in cuentan(r)] == [0.8] and list(no_cuentan(r)) == ["duplicada"]


def test_ca9_una_entrega_y_una_ayuda_de_la_misma_fecha_son_la_misma_ayuda():
    r = calcular(entrega("reportada", dia(10)), ayuda(0.9, dia(10)))
    assert r.probabilidad == pytest.approx(0.90)


def test_ca9_fechas_distintas_son_ayudas_distintas_y_se_combinan():
    r = calcular(ayuda(0.5, dia(10)), ayuda(0.8, dia(11)))
    assert r.probabilidad == pytest.approx(1 - 0.5 * 0.2)


# ------------------------------------------------------------------------ CA-11

def test_ca11_el_resultado_no_depende_del_orden_ni_de_las_repeticiones():
    evidencias = [
        entrega("reportada", dia(5), clave="entrega:X"), entrega("confirmada", dia(5), clave="entrega:X"),
        ayuda(0.7, dia(6)), ayuda(0.5, dia(6), clave="registro:otra"), coincidencia(0.7, 0.5, fecha=dia(7)),
        entrega("programada", dia(8)), ayuda(0.8, None, clave="registro:sin-fecha"),
    ]
    esperado = motor.calcular_puntaje(evidencias, periodo=PERIODO)
    for permutacion in itertools.islice(itertools.permutations(evidencias), 0, None, 211):
        assert motor.calcular_puntaje(list(permutacion), periodo=PERIODO) == esperado
    repetidas = [*evidencias, *evidencias]
    assert motor.calcular_puntaje(repetidas, periodo=PERIODO) == esperado


# ------------------------------------------------------------------------ CA-12

def test_ca12_las_lineas_propias_van_de_mayor_a_menor_factor_con_su_acumulado_y_debajo_las_que_no_cuentan():
    r = calcular(ayuda(0.5, dia(10)), entrega("confirmada", dia(11)), ayuda(0.7, dia(12)),
                 entrega("programada", dia(13)), ayuda(0.8, None, clave="registro:sin-fecha"), ajeno=0.6)
    propias = cuentan(r)
    assert [m["factor"] for m in propias] == [0.95, 0.7, 0.5]
    assert [m["acumulado"] for m in propias] == [pytest.approx(0.95), pytest.approx(1 - 0.05 * 0.3), pytest.approx(1 - 0.05 * 0.3 * 0.5)]
    assert set(propias[0]) == {"origen", "tipo", "archivo_origen", "fecha", "peso", "certeza", "factor", "cuenta", "razon", "acumulado"}
    orden = [("otra" if m["origen"] == "otra entidad" else "propia" if m["cuenta"] else "no cuenta") for m in r.motivos]
    assert orden == ["propia", "propia", "propia", "otra", "no cuenta", "no cuenta"]
    assert r.probabilidad == pytest.approx(1 - 0.05 * 0.3 * 0.5 * 0.4)  # el total incluye lo ajeno


def test_ca12_la_evidencia_de_otra_entidad_es_una_sola_linea_sin_ningun_detalle():
    r = calcular(ajeno=0.95)
    assert r.motivos == [{"origen": "otra entidad", "tipo": "evidencia de otra entidad", "cuenta": True}]
    assert r.probabilidad == pytest.approx(0.95)
    # Dos entidades que suman más no agregan líneas: no se deja contar cuántas son.
    assert calcular(ajeno=0.995).motivos == r.motivos


# ------------------------------------------------------------------------ CA-16 y CL-3

def test_ca16_un_peso_nuevo_cambia_el_valor_y_el_resultado_registra_la_version_que_uso():
    inicial = calcular(entrega("reportada"))
    nuevos = motor.PARAMETROS_INICIALES.con_cambios(peso_entrega_reportada=0.5)
    cambiado = calcular(entrega("reportada"), parametros=nuevos)
    assert (inicial.probabilidad, cambiado.probabilidad) == (0.6, 0.5)
    assert inicial.parametros["version"] == "adr-0007/1" and cambiado.parametros["version"] == "adr-0007/2"
    assert cambiado.parametros["peso_entrega_reportada"] == 0.5


@pytest.mark.parametrize("cambio", [
    {"peso_entrega_confirmada": 1.2}, {"peso_entrega_confirmada": -0.1}, {"peso_entrega_reportada": 1.01},
    {"peso_entrega_reportada": float("nan")}, {"certeza_maxima_de_fuente": 1.5}, {"certeza_maxima_de_fuente": -0.2},
    {"certeza_maxima_de_fuente": True}, {"certeza_maxima_de_fuente": "0,9"},
])
def test_cl3_un_peso_o_una_certeza_fuera_de_0_a_1_se_rechaza_al_configurarlo(cambio):
    with pytest.raises(ValorInvalido):
        motor.PARAMETROS_INICIALES.con_cambios(**cambio)


def test_cl3_la_certeza_maxima_debe_quedar_por_debajo_de_una_entrega_confirmada():
    with pytest.raises(ValorInvalido, match="por debajo"):
        motor.PARAMETROS_INICIALES.con_cambios(certeza_maxima_de_fuente=0.95)
    with pytest.raises(ValorInvalido, match="reportada"):
        motor.PARAMETROS_INICIALES.con_cambios(peso_entrega_reportada=0.95)


@pytest.mark.parametrize("certeza", [1.5, -0.1, float("nan")])
def test_cl3_una_certeza_de_la_fuente_fuera_de_rango_se_rechaza_al_calcular(certeza):
    with pytest.raises(ValorInvalido):
        calcular(ayuda(certeza))


def test_cl3_un_periodo_invertido_se_rechaza():
    with pytest.raises(ValorInvalido):
        Periodo(date(2027, 1, 2), date(2027, 1, 1))


def test_una_clase_de_evidencia_desconocida_falla_en_vez_de_valer_cero():
    with pytest.raises(ValorInvalido):
        calcular(Evidencia("x", "invento", dia(5)))


# ------------------------------------------------------------------------ CL-1

def _evidencia_al_azar(azar: random.Random, n: int) -> Evidencia:
    fecha = azar.choice([date(2026, 12, azar.randint(1, 28)), None, date(2027, 4, 1)])
    clase = azar.choice(motor.CLASES)
    if clase == motor.CLASE_ENTREGA:
        return Evidencia(f"e{n}", clase, fecha, estado=azar.choice(motor.ORDEN_DE_ESTADOS))
    if clase == motor.CLASE_AYUDA:
        return Evidencia(f"a{n}", clase, fecha, certeza_fuente=azar.random(), entregada=azar.random() > 0.2)
    return Evidencia(f"c{n}", clase, fecha, estado=azar.choice(["pendiente", "rechazada", "confirmada"]),
                     certeza_fuente=azar.random(), puntaje_coincidencia=azar.random(), banda=azar.choice(["muy alta", "media", "baja"]))


def test_cl1_una_evidencia_nueva_nunca_baja_el_valor():
    azar = random.Random(17)
    for _ in range(300):
        evidencias = [_evidencia_al_azar(azar, n) for n in range(azar.randint(0, 8))]
        nueva = _evidencia_al_azar(azar, 99)
        antes = motor.calcular_puntaje(evidencias, periodo=PERIODO)
        despues = motor.calcular_puntaje([*evidencias, nueva], periodo=PERIODO)
        assert despues.probabilidad >= antes.probabilidad, (evidencias, nueva)
        assert 0.0 <= despues.probabilidad <= 1.0


def test_cl1_un_factor_ajeno_mayor_tampoco_baja_el_valor():
    assert calcular(entrega("reportada"), ajeno=0.3).probabilidad >= calcular(entrega("reportada")).probabilidad


# ------------------------------------------------------------------------ CL-6 y CL-7

def test_cl6_sin_ninguna_evidencia_de_ese_tipo_el_valor_es_cero_sin_error():
    r = calcular()
    assert r.probabilidad == 0.0 and r.parametros["version"] == "adr-0007/1"


def test_cl7_una_observacion_desestimada_vuelve_a_contar_y_una_sostenida_sigue_en_cero():
    # El contrato lee el estado vigente de la entrega: el motor da su valor en cada momento.
    antes = calcular(entrega("confirmada", dia(5), clave="entrega:X"))
    observada = calcular(entrega("observada", dia(5), clave="entrega:X"))
    desestimada = calcular(entrega("confirmada", dia(5), clave="entrega:X"))
    sostenida = calcular()  # la entrega se anula: ya no es evidencia, y su fila sigue guardada en la base
    assert (antes.probabilidad, observada.probabilidad, desestimada.probabilidad, sostenida.probabilidad) == (0.95, 0.0, 0.95, 0.0)


# ------------------------------------------------------------------------ CA-14 y pureza

def test_ca14_el_motor_no_tiene_ningun_umbral_que_filtre_por_puntaje():
    arbol = ast.parse((SRC / "app/modulos/puntaje/motor.py").read_text(encoding="utf-8"))
    orden = (ast.Lt, ast.LtE, ast.Gt, ast.GtE)
    comparaciones = [ast.unparse(n) for n in ast.walk(arbol)
                     if isinstance(n, ast.Compare) and any(isinstance(o, orden) for o in n.ops)]
    sobre_el_valor = [c for c in comparaciones if any(p in c for p in ("probabilidad", "porcentaje", "puntaje"))]
    assert sobre_el_valor == []


@pytest.mark.parametrize("texto, canonico", [
    ("Kit de Mercado", "kit de alimentos"), ("  mercado   solidario ", "kit de alimentos"),
    ("Kit de Recuperación", "kit de recuperación"), ("kit de recuperacion", "kit de recuperación"),
    ("kit de herramientas", "kit de recuperación"), ("Apoyo Económico", "dinero"),
])
def test_el_tipo_de_apoyo_se_compara_por_el_catalogo_unico(texto, canonico):
    assert motor.normalizar_tipo(texto) == canonico


def test_un_tipo_que_el_catalogo_no_conoce_se_compara_como_texto_sin_inventarle_un_tipo():
    assert motor.normalizar_tipo("  Subsidio   de TRANSPORTE ") == "subsidio de transporte"
    assert motor.normalizar_tipo("kit de alimentos y algo más") == "kit de alimentos y algo mas"
    assert motor.normalizar_tipo("") == ""


def test_el_motor_es_puro_no_importa_datos_modulos_ni_entrada_salida():
    arbol = ast.parse((SRC / "app/modulos/puntaje/motor.py").read_text(encoding="utf-8"))
    importados = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.Import):
            importados |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            importados.add(("." * n.level) + (n.module or ""))
    assert importados <= {"__future__", "math", "unicodedata", "collections.abc", "dataclasses", "datetime", "typing",
                          "...nucleo.datos.protocolo", "...nucleo.catalogos"}  # el catálogo es una función pura de texto
    llamadas = {n.func.id for n in ast.walk(arbol) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert not llamadas & {"open", "print", "input", "eval", "exec"}
