"""El cruce entre entidades devuelve solo agregados: un número o un conjunto de tipos de apoyo."""

from __future__ import annotations

from datetime import date

import pytest

from app.nucleo import cruce, datos, seudonimo
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

PESOS = {"confirmada": 0.95, "reportada": 0.60}
ALIMENTOS = "kit de alimentos"


@pytest.fixture(params=["json", pytest.param("postgres", marks=pytest.mark.postgres)])
def almacen(request):
    nuevo = AlmacenJson() if request.param == "json" else AlmacenPostgres(request.getfixturevalue("base_pg").pool)
    datos.reiniciar(nuevo)  # el cruce recorre las organizaciones del almacén activo
    yield nuevo


def persona(documento: str):
    return seudonimo.seudonimo_documento("CC", documento)


def factor(sesion, documento: str, tipo: str, inicio=date(2026, 11, 1), fin=date(2027, 2, 28)) -> float:
    return cruce.factor_de_otras_entidades(
        sesion, persona=persona(documento), tipo_apoyo=tipo, periodo=(inicio, fin), pesos=PESOS, certeza_maxima=0.90)


def test_el_factor_de_otras_entidades_es_solo_un_numero(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s:
        diego = factor(s, "1000000124", ALIMENTOS)  # entrega confirmada de la Fundación
        assert isinstance(diego, float) and diego == pytest.approx(0.95)


@pytest.mark.parametrize("documento,tipo,inicio,fin,esperado", [
    ("1000000124", ALIMENTOS, date(2026, 11, 1), date(2027, 2, 28), 0.95),   # Diego: confirmada de la Fundación
    ("1000000124", "bono de arriendo", date(2026, 11, 1), date(2027, 2, 28), 0.0),  # otro tipo de apoyo no cuenta
    ("1000000124", ALIMENTOS, date(2026, 12, 1), date(2027, 2, 28), 0.0),    # la entrega fue el 22 de noviembre
    ("1000000112", "bono de arriendo", date(2026, 12, 1), date(2027, 3, 31), 0.70),  # Camila: ayuda de la Fundación, certeza 0,7
    ("1000000112", "bono de arriendo", date(2026, 12, 4), date(2027, 3, 31), 0.0),   # el 3 de diciembre queda fuera
    ("1000000002", ALIMENTOS, date(2026, 11, 1), date(2027, 2, 28), 0.0),    # Marta: nada en otras entidades
    ("1000000999", ALIMENTOS, date(2026, 11, 1), date(2027, 2, 28), 0.0),    # nadie
])
def test_el_factor_respeta_el_tipo_y_el_periodo(personas, documento, tipo, inicio, fin, esperado):
    with datos.sesion(personas["entidad_a"]) as s:
        assert factor(s, documento, tipo, inicio, fin) == pytest.approx(esperado)


def test_lo_propio_no_cuenta_como_ajeno(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        assert factor(s, "1000000118", ALIMENTOS) == 0.0  # z3-01: su entrega confirmada es de la Alcaldía
    with datos.sesion(personas["entidad_b"]) as s:
        assert factor(s, "1000000124", ALIMENTOS) == 0.0  # Diego: la entrega es de la Fundación; la Alcaldía no tiene nada de él


def test_las_evidencias_de_varias_entidades_se_combinan(personas):
    # La Alcaldía vista desde la Fundación y desde la ciudadanía: Juan tiene un kit de alimentos de la
    # Fundación (certeza 0,8) pero para la Fundación esa es evidencia propia.
    with datos.sesion(personas["entidad_b"]) as s:
        assert factor(s, "1000000001", ALIMENTOS) == 0.0
    with datos.sesion(personas["entidad_a"]) as s:
        assert factor(s, "1000000001", ALIMENTOS) == pytest.approx(0.8)  # la certeza de ese archivo


def test_los_tipos_de_apoyo_ajenos_son_solo_nombres_de_tipo(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        juan = cruce.tipos_de_apoyo_en_otras_entidades(s, seudonimo.seudonimos_candidatos("CC", "1000000001"), PESOS)
        diego = cruce.tipos_de_apoyo_en_otras_entidades(s, seudonimo.seudonimos_candidatos("CC", "1000000124"), PESOS)
        marta = cruce.tipos_de_apoyo_en_otras_entidades(s, seudonimo.seudonimos_candidatos("CC", "1000000002"), PESOS)
    assert juan == {ALIMENTOS} and diego == {ALIMENTOS} and marta == set()


def test_el_telefono_lleva_al_registro_ciudadano_solo_con_su_identificador(almacen, personas):
    """#128, CA-3: en los dos backends el teléfono da la señal y el local solo la refuerza."""
    from uuid import uuid4

    from app.modulos.registro import contrato as registro
    from app.nucleo.claims import Claims

    with almacen.sesion(Claims(uuid4(), None, "comerciante")) as s:
        rosa = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="2000000090", contacto={"nombre": "Rosa Díaz", "telefono": "3009990090"},
            negocio={"nombre": "Panadería Rosa", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
    telefono = seudonimo.indice_ciego("telefono", "300 999 0090")
    otro = seudonimo.indice_ciego("telefono", "3001112299")
    with almacen.sesion(personas["entidad_a"]) as s:
        solo_telefono = cruce.registros_ciudadanos_por_telefono(s, {telefono: [], otro: []})
        con_local = cruce.registros_ciudadanos_por_telefono(s, {telefono: ["PANADERIA rosa"]})
        solo_local = cruce.registros_ciudadanos_por_telefono(s, {otro: ["Panadería Rosa"]})
    clave = (cruce._b64(telefono[0]), telefono[1])
    assert solo_telefono == [(clave, rosa["beneficiario_id"], "telefono")]
    assert con_local == [(clave, rosa["beneficiario_id"], "telefono y local")]
    assert solo_local == []


def test_un_telefono_compartido_devuelve_todos_sus_registros(almacen, personas):
    """Revisión del #145: con un registro por teléfono, tomar uno escondía al otro para siempre."""
    from uuid import uuid4

    from app.modulos.registro import contrato as registro
    from app.nucleo.claims import Claims

    ids = set()
    for documento, local in (("2000000091", "Taller Uno"), ("2000000092", "Taller Dos")):
        with almacen.sesion(Claims(uuid4(), None, "comerciante")) as s:
            ids.add(registro.registrar_comerciante(
                s, tipo_documento="CC", numero_documento=documento, contacto={"nombre": "Familia Ruiz", "telefono": "3009990091"},
                negocio={"nombre": local, "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
                acepta_tratamiento=True)["beneficiario_id"])
    telefono = seudonimo.indice_ciego("telefono", "3009990091")
    with almacen.sesion(personas["entidad_a"]) as s:
        encontrados = cruce.registros_ciudadanos_por_telefono(s, {telefono: ["Taller Dos"]})
    assert {r for _, r, _ in encontrados} == ids
    assert sorted(senal for _, _, senal in encontrados) == ["telefono", "telefono y local"]
