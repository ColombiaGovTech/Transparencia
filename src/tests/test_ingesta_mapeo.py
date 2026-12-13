"""Pruebas del mapeo por reglas y del análisis de extremo a extremo (issue [15] #15)."""

from __future__ import annotations

import pytest

from app.modulos.ingesta import mapeo
from app.modulos.ingesta.analisis import (
    ESTADO_LISTO,
    ESTADO_REQUIERE_ENCABEZADO,
    ESTADO_REQUIERE_HOJA,
    ESTADO_REQUIERE_RESOLVER_MAPEO,
    analizar_archivo,
)
from app.modulos.ingesta.limites import ArchivoInvalido
from app.modulos.ingesta.mapeo import CAMPOS_DESTINO, proponer_mapeo
from app.nucleo.datos.esquema import TABLAS

from .ayuda_ingesta import construir_csv, construir_xlsx

# --- CONSTANTS ------------------------------------------------------------

CERTEZA_FUENTE = 0.8
ENCABEZADOS_A = ["Nombre completo", "Celular", "Ciudad", "Tipo de ayuda", "Fecha entrega", "Referencia"]
ENCABEZADOS_B = ["Beneficiario", "Teléfono", "Municipio", "Apoyo", "Fecha", "Dato"]
FILAS = [
    ["ana maría PÉREZ", "310 555 0101", "cali", "Alimentos", "03/04/2026", "x1"],
    ["Luis de la Cruz", "+57 320 555 0102", "Pereira", "herramientas", "2026-04-05", "x2"],
]


# --- RULE-BASED MAPPING TESTS ----------------------------------------------

# Tests the behavior of this case.
def test_encabezados_distintos_dan_el_mismo_mapeo_y_la_dudosa_queda_sin_mapear() -> None:
    campos_a = [a.campo for a in proponer_mapeo(ENCABEZADOS_A, FILAS).asignaciones]
    campos_b = [a.campo for a in proponer_mapeo(ENCABEZADOS_B, FILAS).asignaciones]
    assert campos_a == campos_b == ["nombre_beneficiario", "telefono", "ciudad", "tipo_apoyo", "fecha", None]


# Tests the behavior of this case.
def test_encabezado_que_no_cuadra_con_los_valores_baja_la_certeza_y_queda_sin_mapear() -> None:
    propuesta = proponer_mapeo(["Teléfono"], [["Ana"], ["Luis"], ["Rosa"]])
    assert propuesta.asignaciones[0].campo is None
    assert [a.encabezado for a in propuesta.columnas_sin_mapear] == ["Teléfono"]


# Tests the behavior of this case.
def test_mapeo_editado_reemplaza_al_propuesto() -> None:
    propuesta = proponer_mapeo(ENCABEZADOS_A, FILAS).con_ediciones({5: "descripcion", 0: None})
    assert propuesta.campo_por_columna[5] == "descripcion"
    assert propuesta.campo_por_columna[0] is None
    assert propuesta.asignaciones[5].origen == mapeo.ORIGEN_PERSONA


# Tests the behavior of this case.
def test_edicion_con_columna_o_campo_inexistente_se_rechaza() -> None:
    propuesta = proponer_mapeo(ENCABEZADOS_A, FILAS)
    with pytest.raises(ValueError, match="columna"):
        propuesta.con_ediciones({99: "ciudad"})
    with pytest.raises(ValueError, match="campo"):
        propuesta.con_ediciones({0: "inventado"})


# Tests the behavior of this case.
def test_dos_columnas_al_mismo_campo_exigen_resolver() -> None:
    propuesta = proponer_mapeo(["Ciudad", "Municipio"], [["Cali", "Cali"]])
    assert propuesta.conflictos == {"ciudad": [0, 1]}


# Tests the behavior of this case.
def test_campos_directos_existen_en_el_esquema_de_registro_ayuda() -> None:
    columnas = TABLAS["registro_ayuda"].por_nombre
    directos = [campo.columna_registro for campo in CAMPOS_DESTINO if campo.columna_registro]
    assert directos and all(nombre in columnas for nombre in directos)


# Tests the behavior of this case.
def test_catalogo_solo_empareja_con_valores_de_traza() -> None:
    assert mapeo.emparejar_con_catalogo(" CALÍ ", mapeo.CIUDADES).valor == "Cali"
    dudoso = mapeo.emparejar_con_catalogo("Manizalez", mapeo.CIUDADES)
    assert (dudoso.estado, dudoso.valor, dudoso.candidato) == (mapeo.ESTADO_DUDOSO, None, "Manizales")
    assert mapeo.emparejar_con_catalogo("Bogotá", mapeo.CIUDADES).estado == mapeo.ESTADO_SIN_CLASIFICAR


# --- END-TO-END TESTS ---------------------------------------------

# Tests the behavior of this case.
def test_csv_y_xlsx_equivalentes_dan_los_mismos_registros() -> None:
    desde_csv = analizar_archivo("a.csv", construir_csv([ENCABEZADOS_A, *FILAS]), certeza_fuente=CERTEZA_FUENTE)
    desde_xlsx = analizar_archivo(
        "a.xlsx", construir_xlsx({"Datos": [ENCABEZADOS_A, *FILAS]}), certeza_fuente=CERTEZA_FUENTE
    )
    assert desde_csv.estado == desde_xlsx.estado == ESTADO_LISTO
    assert [f.fila.valores for f in desde_csv.informe.filas] == [f.fila.valores for f in desde_xlsx.informe.filas]
    assert desde_csv.informe.filas[0].fila.valores["fecha"] == "2026-04-03"


# Tests the behavior of this case.
def test_archivo_sin_encabezado_pide_confirmacion_y_no_adivina() -> None:
    contenido = construir_csv([["3105550101", "3205550102"], ["3105550103", "3205550104"]])
    resultado = analizar_archivo("a.csv", contenido, certeza_fuente=CERTEZA_FUENTE)
    assert resultado.estado == ESTADO_REQUIERE_ENCABEZADO
    assert resultado.encabezados == ["columna_1", "columna_2"]
    assert resultado.informe is None
    confirmado = analizar_archivo("a.csv", contenido, certeza_fuente=CERTEZA_FUENTE, primera_fila_es_encabezado=False)
    assert confirmado.estado == ESTADO_LISTO and len(confirmado.informe.filas) == 2


# Tests the behavior of this case.
def test_varias_hojas_sin_elegir_pide_la_hoja() -> None:
    contenido = construir_xlsx({"Uno": [ENCABEZADOS_A, *FILAS], "Dos": [["x"], ["y"]]})
    resultado = analizar_archivo("a.xlsx", contenido, certeza_fuente=CERTEZA_FUENTE)
    assert resultado.estado == ESTADO_REQUIERE_HOJA and resultado.hojas == ["Uno", "Dos"]


# Tests the behavior of this case.
def test_conflicto_de_mapeo_detiene_el_analisis_hasta_resolverlo() -> None:
    contenido = construir_csv([["Ciudad", "Municipio", "Apoyo"], ["Cali", "Cali", "dinero"]])
    resultado = analizar_archivo("a.csv", contenido, certeza_fuente=CERTEZA_FUENTE)
    assert resultado.estado == ESTADO_REQUIERE_RESOLVER_MAPEO and resultado.informe is None
    resuelto = analizar_archivo("a.csv", contenido, certeza_fuente=CERTEZA_FUENTE, ediciones_de_mapeo={1: None})
    assert resuelto.estado == ESTADO_LISTO


# Tests the behavior of this case.
def test_certeza_invalida_se_rechaza_antes_de_leer() -> None:
    contenido = construir_csv([ENCABEZADOS_A, *FILAS])
    for certeza in (None, -0.1, 1.1, float("nan"), True):
        with pytest.raises(ValueError, match="certeza"):
            analizar_archivo("a.csv", contenido, certeza_fuente=certeza)  # type: ignore[arg-type]


# Tests the behavior of this case.
def test_formula_sin_valor_del_xlsx_deja_la_fila_por_revisar() -> None:
    filas = [["Ciudad", "Tipo de apoyo", "Dirección"], ["Cali", "dinero", ("f", None)], ["Cali", "dinero", "Calle 1"]]
    resultado = analizar_archivo("a.xlsx", construir_xlsx({"Datos": filas}), certeza_fuente=CERTEZA_FUENTE)
    assert [f.estado for f in resultado.informe.filas] == ["por_revisar", "lista"]


# Tests the behavior of this case.
def test_analizar_no_escribe_en_ningun_repositorio(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.nucleo import datos

    # Tests prohibido.
    def prohibido(*_: object, **__: object) -> None:
        raise AssertionError("El análisis no debe tocar el repositorio.")

    monkeypatch.setattr(datos, "repositorio", prohibido, raising=False)
    analizar_archivo("a.csv", construir_csv([ENCABEZADOS_A, *FILAS]), certeza_fuente=CERTEZA_FUENTE)


# Tests the behavior of this case.
def test_archivo_con_solo_filas_vacias_da_error() -> None:
    with pytest.raises(ArchivoInvalido, match="no tiene filas"):
        analizar_archivo("a.csv", b",,\n,,\n", certeza_fuente=CERTEZA_FUENTE)
