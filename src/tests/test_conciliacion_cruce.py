"""Cruce entre entidades, señal del registro ciudadano y jornadas del #16 (ADR 0006, CA-11 a CA-13 y CA-15)."""

from __future__ import annotations

import json
from datetime import date
from uuid import UUID, uuid4

import pytest

from app.modulos.conciliacion import contrato as conciliacion
from app.modulos.entregas import contrato as entregas
from app.modulos.identidad import contrato as identidad
from app.modulos.registro import contrato as registro
from app.nucleo import cruce, datos
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Prohibido

from .test_conciliacion_contrato import _escenario_rosalba, _fila, _importar, _miembro, _por_fecha

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

# --- CONSTANTS ------------------------------------------------------------

CLASES = (None, "posible duplicado", "posible complemento")


# --- HELPERS --------------------------------------------------------------

# A person of entity A's padrón that entity B reports with one support type in its files.
def _persona_con_apoyo_en_b(personas, doc: str, apoyo: str) -> None:
    with datos.sesion(personas["entidad_a"]) as s:
        _miembro(s, doc, "Gloria Betancur", "3009990040")
    with datos.sesion(personas["entidad_b"]) as s:
        _importar(s, [_fila("2026-11-20", doc=doc, nombre="Gloria Betancur", apoyo=apoyo)], "fundacion_prueba_ficticia.csv")


# --- MAIN -----------------------------------------------------------------

# CA-12: the same support type elsewhere is "posible duplicado", another type is "posible complemento", nothing is None.
def test_el_cruce_devuelve_solo_la_clase(personas):
    _persona_con_apoyo_en_b(personas, "2000000040", "kit de alimentos")
    with datos.sesion(personas["entidad_a"]) as s:
        _miembro(s, "2000000041", "Sin Apoyo Ajeno", "3009990041")
        assert conciliacion.clasificar_cruce(s, "CC", "2000000040", "kit de alimentos") == "posible duplicado"
        assert conciliacion.clasificar_cruce(s, "CC", "2000000040", "Kit de Alimentos") == "posible duplicado"
        assert conciliacion.clasificar_cruce(s, "CC", "2000000040", "bono de arriendo") == "posible complemento"
        assert conciliacion.clasificar_cruce(s, "CC", "2000000041", "kit de alimentos") is None


# CA-12 with the shared catalog: two spellings of the same support type are the same type, in both entities.
def test_el_cruce_usa_el_catalogo_de_tipos_de_apoyo(personas):
    _persona_con_apoyo_en_b(personas, "2000000044", "kit de alimentos")
    with datos.sesion(personas["entidad_a"]) as s:
        assert conciliacion.clasificar_cruce(s, "CC", "2000000044", "Mercado Solidario") == "posible duplicado"
        assert conciliacion.clasificar_cruce(s, "CC", "2000000044", "ayuda alimentaria") == "posible duplicado"
        assert conciliacion.clasificar_cruce(s, "CC", "2000000044", "apoyo en dinero") == "posible complemento"
        assert conciliacion.clasificar_cruce(s, "CC", "2000000044", "algo fuera del catálogo") == "posible complemento"


# CA-12: the answer is one of two strings: no entity, no support, no score.
def test_el_cruce_no_devuelve_nada_mas_que_la_clase(personas):
    _persona_con_apoyo_en_b(personas, "2000000042", "mercado")
    with datos.sesion(personas["entidad_a"]) as s:
        for apoyo in ("mercado", "kit de alimentos", "bono de arriendo", ""):
            resultado = conciliacion.clasificar_cruce(s, "CC", "2000000042", apoyo)
            assert resultado in CLASES and (resultado is None or type(resultado) is str)
            assert "Fundaci" not in json.dumps(resultado) and "mercado" not in json.dumps(resultado)


# CA-13: a record outside the entity's padrón returns no class and other entities are not even queried.
def test_un_registro_ajeno_al_padron_no_devuelve_clase_ni_consulta_a_otras_entidades(personas, monkeypatch):
    _persona_con_apoyo_en_b(personas, "2000000043", "kit de alimentos")
    llamadas: list[object] = []
    original = cruce.tipos_de_apoyo_en_otras_entidades

    def espiar(*args, **kwargs):
        llamadas.append(args)
        return original(*args, **kwargs)

    monkeypatch.setattr(cruce, "tipos_de_apoyo_en_otras_entidades", espiar)
    with datos.sesion(personas["entidad_a"]) as s:
        assert conciliacion.clasificar_cruce(s, "CC", "2000000099", "kit de alimentos") is None
    with datos.sesion(personas["entidad_b"]) as s:  # la persona es del padrón de A, no del de B
        assert conciliacion.clasificar_cruce(s, "CC", "2000000043", "kit de alimentos") is None
    assert llamadas == []


# Only an entity asks for the cross; delivery staff, merchants and citizens cannot.
def test_el_cruce_es_solo_de_las_entidades(personas):
    for claims in (personas["entregador_a"], personas["comerciante_a"], Claims()):
        with datos.sesion(claims) as s, pytest.raises(Prohibido):
            conciliacion.clasificar_cruce(s, "CC", "2000000043", "kit de alimentos")


# CA-11: a self-registered beneficiary shows up as a signal for the entity whose file includes them, and not before.
def test_el_registro_ciudadano_aparece_como_senal_al_importar_el_archivo_que_lo_incluye(personas):
    with datos.sesion(Claims(uuid4(), None, "comerciante")) as s:
        creado = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="2000000050", contacto={"nombre": "Ligia Arango", "telefono": "3009990050"},
            negocio={"nombre": "Modas Arango", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
    with datos.sesion(personas["entidad_a"]) as s:
        assert creado["beneficiario_id"] not in {f["registro_ciudadano_id"] for f in conciliacion.senales_de_registro_ciudadano(s)}
        _importar(s, [_fila("2026-11-21", doc="2000000050", nombre="Ligia Arango", telefono="3009990050", negocio="Modas Arango")])
        senales = {f["registro_ciudadano_id"]: f for f in conciliacion.senales_de_registro_ciudadano(s)}
    senal = senales[creado["beneficiario_id"]]
    assert senal == {"registro_ciudadano_id": creado["beneficiario_id"], "clase": "posible complemento", "senal": "documento"}
    for dato in ("Ligia", "Arango", "2000000050", "3009990050", "Modas"):
        assert dato not in json.dumps(senales)


# #109: the recorrido of Juan. He registers on his own; the foundation's file has his phone and his local but no document.
# With only the exact document as signal, the entity is not told that a record that may be Juan's exists.
def test_la_senal_del_registro_ciudadano_tambien_nace_del_telefono_y_el_local(personas):
    with datos.sesion(Claims(uuid4(), None, "comerciante")) as s:
        juan = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="2000000060", contacto={"nombre": "Juan Pérez", "telefono": "3009990060"},
            negocio={"nombre": "Donde Juancho", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
    with datos.sesion(personas["entidad_a"]) as s:
        _importar(s, [_fila("2026-11-22", nombre="Juan P.", telefono="300 999 0060", negocio="Donde Juancho")])
        senales = {f["registro_ciudadano_id"] for f in conciliacion.senales_de_registro_ciudadano(s)}
    assert juan["beneficiario_id"] in senales


# CA-3 (#128): the phone gives the signal; the shop name only reinforces it and never travels in the answer.
def test_la_senal_por_telefono_dice_si_tambien_coincide_el_local_y_no_trae_datos(personas):
    with datos.sesion(Claims(uuid4(), None, "comerciante")) as s:
        marta = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="2000000070", contacto={"nombre": "Marta Gil", "telefono": "3009990070"},
            negocio={"nombre": "Miscelánea Marta", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
    with datos.sesion(personas["entidad_a"]) as s:
        _importar(s, [_fila("2026-11-23", nombre="M. Gil", telefono="300-999-0070", negocio="MISCELANEA  marta")])
        senal = {f["registro_ciudadano_id"]: f for f in conciliacion.senales_de_registro_ciudadano(s)}[marta["beneficiario_id"]]
    assert senal == {"registro_ciudadano_id": marta["beneficiario_id"], "clase": "posible complemento", "senal": "telefono y local"}


def test_el_local_de_otra_fila_no_refuerza_la_senal_por_telefono(personas):
    """Revisión del #145: el local tiene que venir en la misma fila que el teléfono."""
    with datos.sesion(Claims(uuid4(), None, "comerciante")) as s:
        lina = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="2000000075", contacto={"nombre": "Lina Mora", "telefono": "3009990075"},
            negocio={"nombre": "Droguería Lina", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
    with datos.sesion(personas["entidad_a"]) as s:
        _importar(s, [_fila("2026-11-25", nombre="L. Mora", telefono="3009990075", negocio="Otro negocio"),
                      _fila("2026-11-25", nombre="Otra", telefono="3001112275", negocio="Droguería Lina")])
        senal = {f["registro_ciudadano_id"]: f for f in conciliacion.senales_de_registro_ciudadano(s)}[lina["beneficiario_id"]]
    assert senal["senal"] == "telefono"


def test_el_nombre_del_local_solo_no_da_senal(personas):
    with datos.sesion(Claims(uuid4(), None, "comerciante")) as s:
        pedro = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="2000000080", contacto={"nombre": "Pedro Ruiz", "telefono": "3009990080"},
            negocio={"nombre": "Tienda Central", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
    with datos.sesion(personas["entidad_a"]) as s:
        _importar(s, [_fila("2026-11-24", nombre="Otra persona", telefono="3001112233", negocio="Tienda Central")])
        senales = {f["registro_ciudadano_id"] for f in conciliacion.senales_de_registro_ciudadano(s)}
    assert pedro["beneficiario_id"] not in senales


# CA-15: someone with matches in all three bands stays available for a jornada and can be included.
def test_una_coincidencia_en_cualquier_banda_no_saca_a_nadie_de_la_jornada(personas, ids):
    importacion, rosalba = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        bandas = {c["banda"] for c in _por_fecha(s, importacion).values()}
        assert bandas == {"muy alta", "media", "baja"}
        jornada = entregas.crear_jornada(
            s, programa_id=UUID(ids.programa("a3")), zona_codigo="CALI-001", nombre="Jornada de prueba (FICTICIO)", fecha=date(2026, 12, 20))
        candidatos = {c["beneficiario_id"] for c in entregas.candidatos_de_jornada(s, UUID(jornada["id"]))}
        assert rosalba["id"] in candidatos
        incluidas = entregas.incluir_en_jornada(s, UUID(jornada["id"]), [UUID(rosalba["id"])])
        assert [e["beneficiario_id"] for e in incluidas] == [rosalba["id"]]
        assert identidad.obtener_beneficiario(s, UUID(rosalba["id"])) is not None
