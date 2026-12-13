"""Exportación segura a CSV (#128, CA-7): ninguna celda importada sale como fórmula."""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal
from pathlib import Path

import pytest

from app.modulos.ingesta.lector_csv import neutralizar_celda_exportacion as regla_de_la_ingesta
from app.nucleo import exportacion

APP = Path(__file__).resolve().parents[1] / "app"
PELIGROSOS = ["=SUM(A1:A2)", "+57 300", "-2+3", "@cmd", "\t=1+1", "\r=1+1", "=HYPERLINK(\"http://x\")"]
INOFENSIVOS = ["Cali", "", "Tienda La 14", "300 123 4567", "'ya citado"]


@pytest.mark.parametrize("valor", PELIGROSOS + INOFENSIVOS)
def test_el_nucleo_aplica_la_misma_regla_que_la_ingesta(valor):
    assert exportacion.neutralizar_celda_exportacion(valor) == regla_de_la_ingesta(valor)


def _leer(texto: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(texto)))


def test_ninguna_celda_de_texto_sale_como_formula():
    texto = exportacion.escribir_csv(["=campo", "ciudad"], [[v, "Cali"] for v in PELIGROSOS])
    filas = _leer(texto)
    assert filas[0] == ["'=campo", "ciudad"]
    for fila, original in zip(filas[1:], PELIGROSOS, strict=True):
        assert fila[0] == "'" + original
        assert fila[0][0] not in exportacion.PREFIJOS_INYECCION_CSV


def test_los_numeros_salen_como_numeros_y_none_vacio():
    filas = _leer(exportacion.escribir_csv(["monto", "ajuste", "tasa", "nota"], [[150000, -2500, Decimal("-0.5"), None]]))
    assert filas[1] == ["150000", "-2500", "-0.5", ""]


def test_un_numero_escrito_como_texto_se_trata_como_texto():
    """Un valor importado siempre llega como texto: "-10" del archivo no se distingue de "-10+cmd"."""
    assert _leer(exportacion.escribir_csv(["v"], [["-10"]]))[1] == ["'-10"]


def test_el_separador_y_las_comillas_se_respetan():
    filas = list(csv.reader(io.StringIO(exportacion.escribir_csv(["a", "b"], [["x;y", '"=1"']], separador=";")), delimiter=";"))
    assert filas[1] == ["x;y", '"=1"']


_ESCRITURA_CSV = re.compile(r"\bcsv\.(writer|DictWriter)\b")


def test_solo_el_nucleo_escribe_csv():
    """La primera exportación que se agregue tiene que pasar por `nucleo.exportacion.escribir_csv`."""
    propio = APP / "nucleo" / "exportacion.py"
    ajenos = [
        str(ruta.relative_to(APP))
        for ruta in sorted(APP.rglob("*.py"))
        if ruta != propio and _ESCRITURA_CSV.search(ruta.read_text(encoding="utf-8"))
    ]
    assert ajenos == [], f"Escriben CSV sin neutralizar: {ajenos}"
