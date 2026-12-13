"""Pruebas de las normalizaciones endurecidas al empezar a guardar de verdad (issue [15] #15).

Datos ficticios. Monto sin redondeos, documento, tipo de documento y correo válidos, columna de tipo de
documento, título sobre los encabezados y teléfono con paréntesis: lo que antes pasaba en silencio o se
descartaba sin aviso ahora va a revisión con su motivo.
"""

from __future__ import annotations

import pytest

from app.modulos.ingesta.analisis import analizar_archivo
from app.modulos.ingesta.mapeo import proponer_mapeo
from app.modulos.ingesta.normalizacion import (
    normalizar_documento,
    normalizar_fila,
    normalizar_monto,
    normalizar_tipo_de_documento,
)
from app.modulos.ingesta.validacion import ESTADO_LISTA

from .ayuda_ingesta import construir_csv

# --- CONSTANTS ------------------------------------------------------------

CERTEZA = 0.7
ENCABEZADOS = ["Tipo Doc", "Documento", "Nombre completo", "Celular", "Correo", "Ciudad", "Tipo de ayuda", "Monto"]
FILA = ["CC", "1099000001", "Ana Ficticia", "3105500001", "Ana.Ficticia@Example.org", "Cali", "kit de alimentos", "150000"]


# --- NORMALIZACIONES ENDURECIDAS -------------------------------------------

# Amounts are whole pesos; anything ambiguous goes to review instead of being cut or guessed.
@pytest.mark.parametrize(
    "texto,esperado",
    [("150000", 150000), ("$ 1.500.000", 1500000), ("1.500.000,00", 1500000), ("COP 300.000", 300000), ("0", 0), (" 25 ", 25),
     ("150.000,75", None), ("1.5.0", None), ("150.50", None), ("-50000", None), ("1,500,000", None), ("12 abc 34", None),
     ("", None), ("$", None), ("mil", None)],
)
def test_el_monto_no_se_redondea_ni_se_corta_en_silencio(texto: str, esperado: int | None) -> None:
    assert normalizar_monto(texto) == esperado


# A document needs a valid number with at least one digit; words and slashes are not documents.
@pytest.mark.parametrize(
    "texto,esperado",
    [("1.099.000.001", "1099000001"), ("900.123.456-7", "9001234567"), ("pa 123456", "PA123456"), ("FICTICIO001", "FICTICIO001"),
     ("N/A", None), ("ABC", None), ("12", None), ("", None), ("sin dato", None)],
)
def test_el_documento_exige_un_numero_valido_con_al_menos_un_digito(texto: str, esperado: str | None) -> None:
    assert normalizar_documento(texto) == esperado


# A document type is two to four letters.
@pytest.mark.parametrize("texto,esperado", [("cc", "CC"), ("C.E.", "CE"), ("NIT", "NIT"), ("X", None), ("12", None), ("", None)])
def test_el_tipo_de_documento_son_de_dos_a_cuatro_letras(texto: str, esperado: str | None) -> None:
    assert normalizar_tipo_de_documento(texto) == esperado


# A row with a bad document, document type or email goes to review with its reason, and the value is not kept.
def test_documento_tipo_y_correo_invalidos_dejan_la_fila_por_revisar() -> None:
    mapeo = proponer_mapeo(ENCABEZADOS, [FILA])
    malas = {
        "El documento no es válido.": ["CC", "N/A", *FILA[2:]],
        "El tipo de documento «X» no es válido.": ["X", *FILA[1:]],
        "El correo no es válido.": [*FILA[:4], "sin arroba", *FILA[5:]],
        "El monto no es válido.": [*FILA[:7], "150.000,75"],
    }
    for motivo, celdas in malas.items():
        fila = normalizar_fila(1, celdas, mapeo)
        assert fila.problemas == [motivo], motivo
    assert normalizar_fila(1, malas["El documento no es válido."], mapeo).valores.get("documento") is None


# A column of document types and one of documents are told apart, and so are alphanumeric documents.
def test_el_encabezado_de_tipo_de_documento_no_se_confunde_con_el_documento() -> None:
    mapeo = proponer_mapeo(["Tipo de documento", "Documento", "Tipo de ayuda"], [["CC", "FICTICIO001", "x"], ["CE", "FICTICIO002", "y"]])
    assert [a.campo for a in mapeo.asignaciones] == ["tipo_documento", "documento", "tipo_apoyo"]


# --- TÍTULO SOBRE LOS ENCABEZADOS -------------------------------------------

# A block of one-cell rows above the header is skipped and counted; with more cells there is nothing to skip.
def test_el_titulo_sobre_los_encabezados_se_omite_y_se_cuenta() -> None:
    cuerpo = construir_csv([["Ciudad", "Tipo de ayuda"], ["Cali", "kit de alimentos"]])
    sin_titulo = analizar_archivo("a.csv", cuerpo, certeza_fuente=CERTEZA)
    con_titulo = analizar_archivo("a.csv", b"Reporte ficticio\n\nSubtitulo\n" + cuerpo, certeza_fuente=CERTEZA)
    assert (sin_titulo.filas_de_titulo, con_titulo.filas_de_titulo) == (0, 2)
    assert con_titulo.encabezados == ["Ciudad", "Tipo de ayuda"] and con_titulo.informe.contar(ESTADO_LISTA) == 1
    assert con_titulo.formas_de_muestra == [["Aaaa", "aaa aa aaaaa…"]]


# More than ten one-cell rows are not a title: nothing is dropped in silence.
def test_once_filas_de_una_celda_no_se_toman_como_titulo() -> None:
    texto = "\n".join(f"Linea {n}" for n in range(11)) + "\nCiudad,Tipo de ayuda\nCali,kit de alimentos"
    assert analizar_archivo("a.csv", texto.encode(), certeza_fuente=CERTEZA, primera_fila_es_encabezado=True).filas_de_titulo == 0


# A formula without a cached value keeps pointing at its own row when a title shifts the rows.
def test_la_marca_de_formula_sigue_a_su_fila_aunque_haya_titulo() -> None:
    from .ayuda_ingesta import construir_xlsx

    libro = construir_xlsx({"H": [["Titulo del reporte"], ["Ciudad", "Tipo de ayuda", "Monto"], ["Cali", "kit de alimentos", "100"], ["Cali", "kit de alimentos", ("f", None)]]})
    resultado = analizar_archivo("t.xlsx", libro, certeza_fuente=CERTEZA)
    assert resultado.filas_de_titulo == 1
    assert [f.estado for f in resultado.informe.filas] == ["lista", "por_revisar"]
    assert "fórmula" in resultado.informe.filas[1].motivos[0]


# --- CATÁLOGO ÚNICO DE TIPOS DE APOYO ---------------------------------------

# A support type goes through the single catalog of TRAZA (nucleo/catalogos.py): canonical value or synonym.
@pytest.mark.parametrize(
    "texto,canonico",
    [("Mercado", "kit de alimentos"), ("alimentos", "kit de alimentos"), ("KIT DE RECUPERACIÓN", "kit de recuperación"),
     ("kit de herramientas", "kit de recuperación"), ("Efectivo", "dinero"), ("arriendo", "bono de arriendo"), ("herramientas", "herramientas")],
)
def test_el_tipo_de_apoyo_sale_con_el_valor_canonico_del_catalogo_unico(texto: str, canonico: str) -> None:
    mapeo = proponer_mapeo(["Ciudad", "Tipo de ayuda"], [["Cali", texto]])
    fila = normalizar_fila(1, ["Cali", texto], mapeo)
    assert fila.valores["tipo_apoyo"] == canonico and not fila.problemas


# A close spelling is only a suggestion and an unknown text is not guessed: both wait for a person.
def test_un_tipo_de_apoyo_parecido_se_sugiere_y_uno_desconocido_no_se_adivina() -> None:
    mapeo = proponer_mapeo(["Ciudad", "Tipo de ayuda"], [["Cali", "kit de alimentos"]])
    parecido = normalizar_fila(1, ["Cali", "kit de alimento"], mapeo)
    assert "tipo_apoyo" not in parecido.valores and parecido.problemas == ["El tipo de apoyo «kit de alimento» es dudoso; ¿es «kit de alimentos»?"]
    desconocido = normalizar_fila(2, ["Cali", "bicicleta"], mapeo)
    assert "tipo_apoyo" not in desconocido.valores and desconocido.problemas == ["El tipo de apoyo «bicicleta» no se pudo clasificar."]
