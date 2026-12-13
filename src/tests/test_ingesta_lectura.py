"""Pruebas de lectura de la ingesta (issue [15] #15): CSV, XLSX, límites, zip-bomb e inyección de fórmulas."""

from __future__ import annotations

import io
import zipfile

import pytest

from app.modulos.ingesta import limites
from app.modulos.ingesta.lector_csv import leer_csv
from app.modulos.ingesta.lector_xlsx import leer_xlsx
from app.modulos.ingesta.limites import ArchivoInvalido, validar_archivo

from .ayuda_ingesta import construir_csv, construir_xlsx

# --- CONSTANTS ------------------------------------------------------------

ENCABEZADO = ["Nombre", "Ciudad", "Dirección"]
FILA = ["José Peña", "Cali", "Calle 5 # 10-20"]
FORMULAS = ['=HYPERLINK("http://evil.example","x")', "=cmd|' /C calc'!A0", "+1+1", "-2+3", "@SUM(A1)"]


# --- SIZE AND FORMAT TESTS ----------------------------------------------

# Tests the behavior of this case.
def test_diez_mib_exactos_pasan_y_un_byte_mas_no() -> None:
    assert validar_archivo("a.csv", b"x" * limites.MAX_BYTES_ARCHIVO) == ".csv"
    with pytest.raises(ArchivoInvalido, match="10 MiB"):
        validar_archivo("a.csv", b"x" * (limites.MAX_BYTES_ARCHIVO + 1))


# Tests the behavior of this case.
@pytest.mark.parametrize("nombre", ["a.pdf", "a.xls", "a.xlsm", "sin_extension", "../a.csv.exe"])
def test_formato_no_admitido(nombre: str) -> None:
    with pytest.raises(ArchivoInvalido, match=r"Solo se admiten archivos \.csv y \.xlsx\."):
        validar_archivo(nombre, b"x")


# Tests the behavior of this case.
def test_archivo_vacio_o_solo_encabezados_da_error_de_filas() -> None:
    from app.modulos.ingesta.analisis import analizar_archivo

    for contenido in (b"", b"Nombre,Ciudad\n"):
        with pytest.raises(ArchivoInvalido, match="no tiene filas para importar"):
            analizar_archivo("a.csv", contenido, certeza_fuente=0.5)


# --- CSV TESTS -----------------------------------------------------------

# Tests the behavior of this case.
@pytest.mark.parametrize("separador", [",", ";"])
@pytest.mark.parametrize("codificacion", ["utf-8", "utf-8-sig", "latin-1"])
def test_csv_conserva_tildes_y_enes(separador: str, codificacion: str) -> None:
    contenido = construir_csv([ENCABEZADO, FILA], separador=separador, codificacion=codificacion)
    assert leer_csv(contenido).filas == [ENCABEZADO, FILA]


# Tests the behavior of this case.
def test_csv_con_celda_demasiado_larga_o_muchas_columnas() -> None:
    with pytest.raises(ArchivoInvalido, match="2.000 caracteres"):
        leer_csv(construir_csv([["a"], ["x" * (limites.MAX_CARACTERES_CELDA + 1)]]))
    with pytest.raises(ArchivoInvalido, match="100 columnas"):
        leer_csv(construir_csv([["c"] * (limites.MAX_COLUMNAS + 1)]))


# Tests the behavior of this case.
def test_csv_con_demasiadas_filas() -> None:
    contenido = construir_csv([["c"]] + [["x"]] * (limites.MAX_FILAS + 1))
    with pytest.raises(ArchivoInvalido, match="50.000 filas"):
        leer_csv(contenido)


# --- XLSX TESTS ----------------------------------------------------------

# Tests the behavior of this case.
def test_xlsx_y_csv_equivalentes_dan_las_mismas_filas() -> None:
    desde_xlsx = leer_xlsx(construir_xlsx({"Datos": [ENCABEZADO, FILA]})).filas
    assert desde_xlsx == leer_csv(construir_csv([ENCABEZADO, FILA])).filas


# Tests the behavior of this case.
def test_xlsx_con_varias_hojas_pide_elegir_y_con_una_la_lee() -> None:
    contenido = construir_xlsx({"Uno": [ENCABEZADO, FILA], "Dos": [["Otra"], ["x"]]})
    sin_elegir = leer_xlsx(contenido)
    assert sin_elegir.requiere_elegir_hoja and sin_elegir.hojas == ["Uno", "Dos"] and sin_elegir.filas == []
    assert leer_xlsx(contenido, "Dos").filas == [["Otra"], ["x"]]
    with pytest.raises(ArchivoInvalido, match="no existe"):
        leer_xlsx(contenido, "Tres")


# Tests the behavior of this case.
def test_xlsx_formula_sin_valor_queda_vacia_y_marca_la_fila() -> None:
    tabla = leer_xlsx(construir_xlsx({"Datos": [ENCABEZADO, ["Ana", ("f", None), "Calle 1"]]}))
    assert tabla.filas[1] == ["Ana", "", "Calle 1"]
    assert tabla.filas_con_formula_sin_valor == frozenset({1})


# Tests the behavior of this case.
def test_xlsx_fecha_por_numero_de_serie_sale_en_iso() -> None:
    tabla = leer_xlsx(construir_xlsx({"Datos": [["Fecha"], [("fecha", 46115)]]}))
    assert tabla.filas[1] == ["2026-04-03"]


# Tests the behavior of this case.
@pytest.mark.parametrize("formula", FORMULAS)
def test_celdas_con_formula_llegan_como_texto_literal(formula: str) -> None:
    assert leer_xlsx(construir_xlsx({"Datos": [["Nombre"], [formula]]})).filas[1] == [formula]
    # 1. The CSV cell is quoted by hand because the helper joins values without escaping.
    celda_csv = '"' + formula.replace('"', '""') + '"'
    assert leer_csv(f"Nombre\n{celda_csv}".encode()).filas[1] == [formula]


# Tests the behavior of this case.
def test_xlsx_rechaza_macros_vinculos_externos_y_dtd() -> None:
    base = {"Datos": [["a"], ["b"]]}
    for extra in ({"xl/vbaProject.bin": b"x"}, {"xl/externalLinks/externalLink1.xml": b"<x/>"}):
        with pytest.raises(ArchivoInvalido, match="no es seguro"):
            leer_xlsx(construir_xlsx(base, extra=extra))
    con_dtd = construir_xlsx(base, extra={"xl/sharedStrings.xml": b'<!DOCTYPE x [<!ENTITY a "b">]><sst/>'})
    with pytest.raises(ArchivoInvalido, match="no es seguro"):
        leer_xlsx(con_dtd)


# Tests the behavior of this case.
def test_xlsx_rechaza_dtd_codificado_en_utf16() -> None:
    dtd = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE x [<!ENTITY a "b">]><sst/>'
    with pytest.raises(ArchivoInvalido, match="no es seguro"):
        leer_xlsx(construir_xlsx({"Datos": [["a"], ["b"]]}, extra={"xl/sharedStrings.xml": dtd.encode("utf-16")}))


# Tests the behavior of this case.
def test_xlsx_zip_bomb_sintetico_es_rechazado() -> None:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as archivo:
        archivo.writestr("relleno.bin", b"\0" * (limites.MAX_BYTES_DESCOMPRIMIDOS + limites.MIB))
    assert len(salida.getvalue()) < limites.MAX_BYTES_ARCHIVO
    with pytest.raises(ArchivoInvalido, match="no es seguro"):
        leer_xlsx(salida.getvalue())


# Tests the behavior of this case.
def test_xlsx_rechaza_entrada_individual_mayor_al_limite() -> None:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_STORED) as archivo:
        archivo.writestr("xl/workbook.xml", b"x" * (limites.MAX_BYTES_POR_ENTRADA + 1))
    with pytest.raises(ArchivoInvalido, match="no es seguro"):
        leer_xlsx(salida.getvalue())


# Tests the behavior of this case.
def test_xlsx_con_demasiadas_entradas_es_rechazado() -> None:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as archivo:
        for numero in range(limites.MAX_ENTRADAS_ZIP + 1):
            archivo.writestr(f"e{numero}.txt", "x")
    with pytest.raises(ArchivoInvalido, match="no es seguro"):
        leer_xlsx(salida.getvalue())


# Tests the behavior of this case.
def test_xlsx_que_no_es_zip_da_error_claro() -> None:
    with pytest.raises(ArchivoInvalido, match="No se pudo leer"):
        leer_xlsx(b"%PDF-1.4 no soy un xlsx")
