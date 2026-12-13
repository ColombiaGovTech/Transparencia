"""El catálogo único de tipos de apoyo: valores canónicos, sinónimos y lo que no empareja."""

from __future__ import annotations

import json

import pytest

from app.nucleo import catalogos
from app.nucleo.catalogos import TIPOS_DE_APOYO, normalizar_tipo_apoyo, sinonimos_de

from .conftest import SRC

DATOS = SRC / "app" / "datos_simulados"


def _tipos_en(archivo: str) -> set[str]:
    filas = json.loads((DATOS / archivo).read_text(encoding="utf-8"))["filas"]
    return {f["tipo_apoyo"] for f in filas}


def test_los_valores_canonicos_son_los_de_la_semilla_y_los_del_glosario():
    assert set(TIPOS_DE_APOYO) == {
        "kit de recuperación", "kit de alimentos", "bono de arriendo", "herramientas", "dinero",
    }


@pytest.mark.parametrize("archivo", ["programas.json", "registros_ayuda.json"])
def test_todo_tipo_de_la_semilla_es_canonico_y_se_normaliza_a_si_mismo(archivo):
    tipos = _tipos_en(archivo)
    assert tipos, archivo
    for tipo in tipos:
        assert tipo in TIPOS_DE_APOYO, f"{archivo}: {tipo!r} no está en el catálogo"
        assert normalizar_tipo_apoyo(tipo) == tipo


def test_la_semilla_de_programas_usa_todos_sus_tipos_en_el_catalogo():
    assert _tipos_en("programas.json") == {"kit de recuperación", "kit de alimentos", "bono de arriendo"}


@pytest.mark.parametrize("tipo", TIPOS_DE_APOYO)
def test_cada_valor_canonico_se_normaliza_a_si_mismo(tipo):
    assert normalizar_tipo_apoyo(tipo) == tipo
    assert normalizar_tipo_apoyo(tipo.upper()) == tipo


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("alimentos", "kit de alimentos"),
        ("Mercado", "kit de alimentos"),
        ("mercado solidario", "kit de alimentos"),
        ("Kit alimenticio", "kit de alimentos"),
        ("Kit de recuperacion", "kit de recuperación"),
        ("KIT DE RECUPERACIÓN", "kit de recuperación"),
        ("kit de herramientas", "kit de recuperación"),
        ("Bono arriendo", "bono de arriendo"),
        ("arriendo", "bono de arriendo"),
        ("herramienta", "herramientas"),
        ("Herramientas", "herramientas"),
        ("efectivo", "dinero"),
        ("Apoyo económico", "dinero"),
    ],
)
def test_los_sinonimos_apuntan_a_su_valor_canonico(texto, esperado):
    assert normalizar_tipo_apoyo(texto) == esperado


@pytest.mark.parametrize(
    "texto",
    ["  kit   de   alimentos  ", "kit\tde\nalimentos", " kit de alimentos ", "Kit  De  ALIMENTOS"],
)
def test_ignora_mayusculas_y_espacios_de_mas(texto):
    assert normalizar_tipo_apoyo(texto) == "kit de alimentos"


def test_ignora_tildes_escritas_de_dos_formas():
    compuesta = "kit de recuperación"
    descompuesta = "kit de recuperación"
    assert normalizar_tipo_apoyo(compuesta) == normalizar_tipo_apoyo(descompuesta) == "kit de recuperación"


@pytest.mark.parametrize(
    "texto",
    [
        None,
        "",
        "   ",
        "ropa",
        "kit",
        "kit de alimento",  # parecido, pero no es un sinónimo declarado: no se adivina
        "kit de recuperaciones",
        "alimentos y arriendo",
        "bono",
        "kit de alimentos.",
    ],
)
def test_lo_que_no_empareja_es_none_y_nunca_se_inventa(texto):
    assert normalizar_tipo_apoyo(texto) is None


@pytest.mark.parametrize("valor", [5, 3.5, b"dinero", ["dinero"], {"tipo": "dinero"}])
def test_un_valor_que_no_es_texto_es_none(valor):
    assert normalizar_tipo_apoyo(valor) is None


def test_ningun_sinonimo_apunta_a_dos_tipos():
    vistos: dict[str, str] = {}
    for tipo in TIPOS_DE_APOYO:
        for clave in sinonimos_de(tipo):
            assert vistos.setdefault(clave, tipo) == tipo, f"{clave!r} está en dos tipos"


def test_los_sinonimos_ya_vienen_normalizados_y_el_canonico_esta_entre_ellos():
    for tipo in TIPOS_DE_APOYO:
        claves = sinonimos_de(tipo)
        assert claves, tipo
        for clave in claves:
            assert clave == clave.lower().strip() and "  " not in clave
            assert not any(ord(c) > 127 for c in clave), f"{clave!r} lleva tildes"
        assert catalogos._clave(tipo) in claves


def test_un_sinonimo_repetido_en_dos_tipos_hace_fallar_el_catalogo(monkeypatch):
    monkeypatch.setattr(
        catalogos,
        "_SINONIMOS_POR_TIPO",
        {"kit de alimentos": ("mercado",), "bono de arriendo": ("Mercado",)},
    )
    with pytest.raises(ValueError, match="Mercado"):
        catalogos._indice()


def test_sinonimos_de_un_tipo_que_no_existe_falla():
    with pytest.raises(KeyError):
        sinonimos_de("ropa")
