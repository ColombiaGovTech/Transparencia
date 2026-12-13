"""Pruebas de normalización, máscara de datos personales y validación (issue [15] #15)."""

from __future__ import annotations

from datetime import date

import pytest

from app.modulos.ingesta.mapeo import proponer_mapeo
from app.modulos.ingesta.normalizacion import (
    MARCADOR_DATO_PROTEGIDO,
    enmascarar_fila,
    normalizar_fecha,
    normalizar_fila,
    normalizar_nombre,
    normalizar_telefono_de_celda,
)
from app.modulos.ingesta.validacion import (
    CERTEZA_MAXIMA,
    ESTADO_EXCLUIDA,
    ESTADO_LISTA,
    ESTADO_POR_REVISAR,
    validar_certeza,
    validar_filas,
)

# --- CONSTANTS ------------------------------------------------------------

ENCABEZADOS = ["Documento", "Nombre", "Celular", "Ciudad", "Tipo de apoyo", "Fecha", "Observación"]
DOCUMENTO_FICTICIO = "1234567890"
FILA_BASE = [DOCUMENTO_FICTICIO, "  ana   PÉREZ ", "310 555 0101", "cali", "ALIMENTOS", "03/04/2026", "recibió 98765432"]


# --- HELPERS --------------------------------------------------------------

# Builds a test mapping from headers and one sample row.
def _mapeo():
    return proponer_mapeo(ENCABEZADOS, [FILA_BASE])


# --- NORMALIZATION TESTS -------------------------------------------------

# Tests the behavior of this case.
def test_formatos_de_fecha_mezclados_dan_un_unico_formato() -> None:
    assert normalizar_fecha("03/04/2026") == date(2026, 4, 3)
    assert normalizar_fecha("2026-04-03") == date(2026, 4, 3)
    assert normalizar_fecha("3-4-2026") == date(2026, 4, 3)


# Tests the behavior of this case.
@pytest.mark.parametrize("texto", ["31/02/2026", "pronto", "", "13/13/2026"])
def test_fechas_invalidas_dan_none(texto: str) -> None:
    assert normalizar_fecha(texto) is None


# Tests the behavior of this case.
def test_telefono_pierde_el_indicativo_y_el_invalido_da_none() -> None:
    assert normalizar_telefono_de_celda("+57 310 555 0101") == "3105550101"
    assert normalizar_telefono_de_celda("12") is None


# Tests the behavior of this case.
def test_nombre_sin_espacios_dobles_y_con_particulas_en_minuscula() -> None:
    assert normalizar_nombre("  luis   DE LA cruz ") == "Luis de la Cruz"


# Tests the behavior of this case.
def test_fila_normalizada_conserva_el_original_enmascarado() -> None:
    fila = normalizar_fila(1, FILA_BASE, _mapeo())
    assert fila.valores["ciudad"] == "Cali" and fila.valores["tipo_apoyo"] == "kit de alimentos"  # "alimentos" es sinónimo del catálogo único
    assert fila.valores["fecha"] == "2026-04-03" and fila.valores["telefono"] == "3105550101"
    assert fila.original_enmascarado[3] == "cali" and not fila.problemas


# Tests the behavior of this case.
def test_fecha_invalida_y_ciudad_sin_clasificar_van_a_por_revisar() -> None:
    fila = normalizar_fila(1, [*FILA_BASE[:3], "Bogotá", "dinero", "31/02/2026", ""], _mapeo())
    assert len(fila.problemas) == 2 and "ciudad" not in fila.valores and "fecha" not in fila.valores


# Tests the behavior of this case.
def test_fila_sin_telefono_ni_direccion_queda_vacia_sin_completar() -> None:
    fila = normalizar_fila(1, ["", "", "", "Cali", "dinero", "", ""], _mapeo())
    assert "telefono" not in fila.valores and "direccion" not in fila.valores and not fila.problemas


# --- PERSONAL DATA MASKING TESTS -----------------------------------

# Tests the behavior of this case.
def test_documento_telefono_y_cifras_largas_no_aparecen_en_la_fila_enmascarada() -> None:
    enmascarada = enmascarar_fila(FILA_BASE, _mapeo())
    texto = " | ".join(enmascarada)
    assert DOCUMENTO_FICTICIO not in texto and "3105550101" not in texto.replace(" ", "")
    assert enmascarada[0] == enmascarada[2] == MARCADOR_DATO_PROTEGIDO
    # 1. An unmapped note contains eight digits in prose, not an identity cell.
    assert enmascarada[1] == "  ana   PÉREZ "


# Tests the behavior of this case.
def test_columna_sin_mapear_con_forma_de_documento_o_correo_se_enmascara() -> None:
    mapeo = proponer_mapeo(["Dato", "Otro", "Otro2"], [["x", "y", "z"]])
    enmascarada = enmascarar_fila([DOCUMENTO_FICTICIO, "ana@example.org", "+57 3105550101"], mapeo)
    assert enmascarada == [MARCADOR_DATO_PROTEGIDO] * 3


# Tests the behavior of this case.
def test_monto_y_fecha_mapeados_no_se_enmascaran() -> None:
    mapeo = proponer_mapeo(["Monto", "Fecha"], [["12345678", "03/04/2026"]])
    assert enmascarar_fila(["12345678", "03/04/2026"], mapeo) == ["12345678", "03/04/2026"]


# --- VALIDATION TESTS ----------------------------------------------------

# Tests the behavior of this case.
def test_filas_por_revisar_listas_y_duplicadas_se_cuentan_aparte() -> None:
    sin_tipo = [FILA_BASE[0], "Ana", "310 555 0101", "Cali", "", "", ""]
    filas = [normalizar_fila(i, f, _mapeo()) for i, f in enumerate([FILA_BASE, FILA_BASE, sin_tipo], start=1)]
    informe = validar_filas(filas, 0.7)
    assert [f.estado for f in informe.filas] == [ESTADO_LISTA, ESTADO_EXCLUIDA, ESTADO_POR_REVISAR]
    assert "Falta el tipo de apoyo." in informe.filas[2].motivos
    assert "Duplicada de la fila 1." in informe.filas[1].motivos
    assert len(informe.guardables) == 1 and informe.contar(ESTADO_POR_REVISAR) == 1


# Tests the behavior of this case.
def test_certeza_tiene_tope_de_090_y_baja_en_filas_por_revisar() -> None:
    sin_ciudad = normalizar_fila(2, ["", "Ana", "", "", "dinero", "", ""], _mapeo())
    informe = validar_filas([normalizar_fila(1, FILA_BASE, _mapeo()), sin_ciudad], 1.0)
    assert informe.filas[0].certeza == CERTEZA_MAXIMA
    assert informe.filas[1].certeza < CERTEZA_MAXIMA


# Tests the behavior of this case.
@pytest.mark.parametrize("certeza", [None, -0.01, 1.01, float("nan"), "0.5", False])
def test_certeza_ausente_o_fuera_de_rango_se_rechaza(certeza: object) -> None:
    with pytest.raises(ValueError, match="certeza"):
        validar_certeza(certeza)  # type: ignore[arg-type]


# Tests the behavior of this case.
def test_certeza_valida_se_conserva_si_no_pasa_el_tope() -> None:
    assert validar_certeza(0.5) == 0.5 and validar_certeza(0) == 0.0
