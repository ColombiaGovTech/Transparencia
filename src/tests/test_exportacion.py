"""Exportación segura a CSV (#128, CA-7): ninguna celda importada sale como fórmula."""

from __future__ import annotations

import ast
import csv
import io
from decimal import Decimal
from pathlib import Path

import pytest

from app.modulos.ingesta.lector_csv import neutralizar_celda_exportacion as regla_de_la_ingesta
from app.nucleo import exportacion

APP = Path(__file__).resolve().parents[1] / "app"
DE_LA_INGESTA = ["=SUM(A1:A2)", "+57 300", "-2+3", "@cmd", "\t=1+1", "\r=1+1", "=HYPERLINK(\"http://x\")"]
# Casos de OWASP (CSV Injection, consultada el 2026-12-13) que la regla de la ingesta no cubre.
AMPLIADOS = ["\n=1+1", "\uff1d1+1", "\uff0b1", "\uff0d1", "\uff20x", " =1+1", "\u00a0=1", "\ufeff=1", "  @cmd"]
PELIGROSOS = DE_LA_INGESTA + AMPLIADOS
INOFENSIVOS = ["Cali", "", "Tienda La 14", "300 123 4567", "'ya citado", " Cali", "a=b"]


@pytest.mark.parametrize("valor", DE_LA_INGESTA + INOFENSIVOS)
def test_lo_que_neutraliza_la_ingesta_tambien_lo_neutraliza_el_nucleo(valor):
    assert exportacion.neutralizar_celda_exportacion(valor) == regla_de_la_ingesta(valor)


@pytest.mark.parametrize("valor", AMPLIADOS)
def test_el_nucleo_tambien_neutraliza_los_casos_ampliados(valor):
    assert exportacion.neutralizar_celda_exportacion(valor) == "'" + valor


@pytest.mark.parametrize("valor", INOFENSIVOS)
def test_lo_inofensivo_sale_igual(valor):
    assert exportacion.neutralizar_celda_exportacion(valor) == valor


def _leer(texto: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(texto)))


def test_ninguna_celda_de_texto_sale_como_formula():
    texto = exportacion.escribir_csv(["=campo", "ciudad"], [[v, "Cali"] for v in PELIGROSOS])
    filas = _leer(texto)
    assert filas[0] == ["'=campo", "ciudad"]
    for fila, original in zip(filas[1:], PELIGROSOS, strict=True):
        assert fila[0] == "'" + original


def test_los_numeros_salen_como_numeros_y_none_vacio():
    texto = exportacion.escribir_csv(["monto", "ajuste", "tasa", "nota"], [[150000, -2500, Decimal("-0.5"), None]])
    assert _leer(texto)[1] == ["150000", "-2500", "-0.5", ""]


def test_un_numero_escrito_como_texto_se_trata_como_texto():
    """Un valor importado siempre llega como texto: "-10" del archivo no se distingue de "-10+cmd"."""
    assert _leer(exportacion.escribir_csv(["v"], [["-10"]]))[1] == ["'-10"]


def test_el_separador_y_las_comillas_se_respetan():
    texto = exportacion.escribir_csv(["a", "b"], [["x;y", '"=1"']], separador=";")
    filas = list(csv.reader(io.StringIO(texto), delimiter=";"))
    assert filas[1] == ["x;y", '"=1"']


# Leen CSV de las entidades; no exportan. Si uno de ellos llegara a escribir CSV, tiene
# que usar `nucleo.exportacion`, y esta lista se revisa en el PR.
LECTORES_DE_CSV = {"modulos/ingesta/lector_csv.py", "modulos/ingesta/_archivos.py"}
PROPIO = "nucleo/exportacion.py"


def _usos_de_csv(codigo: str) -> list[str]:
    usos = []
    for nodo in ast.walk(ast.parse(codigo)):
        if isinstance(nodo, ast.Import) and any(a.name == "csv" for a in nodo.names):
            usos.append("import csv")
        elif isinstance(nodo, ast.ImportFrom) and nodo.module == "csv":
            usos.append("from csv import")
        elif isinstance(nodo, ast.Attribute) and nodo.attr == "to_csv":
            usos.append(".to_csv")
        elif isinstance(nodo, ast.Constant) and isinstance(nodo.value, str) and "text/csv" in nodo.value.lower():
            usos.append("text/csv")
    return usos


def test_la_guarda_detecta_las_formas_de_escribir_csv():
    assert _usos_de_csv("from csv import writer") == ["from csv import"]
    assert _usos_de_csv("import csv as c") == ["import csv"]
    assert _usos_de_csv("df.to_csv('x')") == [".to_csv"]
    assert _usos_de_csv("r = Response(media_type='text/csv')") == ["text/csv"]
    assert _usos_de_csv("# csv.writer en un comentario no cuenta") == []


def test_solo_el_nucleo_escribe_csv():
    """La primera exportación que se agregue tiene que pasar por `nucleo.exportacion.escribir_csv`."""
    ajenos = []
    for ruta in sorted(APP.rglob("*.py")):
        relativa = ruta.relative_to(APP).as_posix()
        if relativa == PROPIO:
            continue
        usos = _usos_de_csv(ruta.read_text(encoding="utf-8"))
        if relativa in LECTORES_DE_CSV:
            usos = [u for u in usos if u not in ("import csv", "from csv import")]
        if usos:
            ajenos.append(f"{relativa}: {sorted(set(usos))}")
    assert ajenos == [], f"Escriben CSV sin pasar por nucleo/exportacion.py: {ajenos}"
