"""Límites de lectura de archivos de la ingesta (issue [15] #15)."""

from __future__ import annotations

from pathlib import PurePath

# --- CONSTANTS ------------------------------------------------------------

MIB = 1024 * 1024
MAX_BYTES_ARCHIVO = 10 * MIB
MAX_FILAS = 50_000
MAX_COLUMNAS = 100
MAX_CARACTERES_CELDA = 2_000
MAX_BYTES_DESCOMPRIMIDOS = 100 * MIB
MAX_BYTES_POR_ENTRADA = 50 * MIB
MAX_RAZON_DE_COMPRESION = 100
MAX_ENTRADAS_ZIP = 200
EXTENSIONES_ADMITIDAS = (".csv", ".xlsx")
# Files up to this many data rows are processed inside the request; larger ones go to the worker (CA-12).
MAX_FILAS_EN_PETICION = 1_000
# Rows per part in the worker; a part is the unit that is saved and resumed (CA-13).
FILAS_POR_PARTE = 500

MENSAJE_FORMATO = "Solo se admiten archivos .csv y .xlsx."
MENSAJE_TAMANO = "El archivo supera el tamaño máximo de 10 MiB."
MENSAJE_SIN_FILAS = "El archivo no tiene filas para importar."
MENSAJE_MUCHAS_FILAS = "El archivo supera las 50.000 filas permitidas."
MENSAJE_MUCHAS_COLUMNAS = "El archivo supera las 100 columnas permitidas."
MENSAJE_CELDA_LARGA = "Una celda supera los 2.000 caracteres permitidos."
MENSAJE_XLSX_PELIGROSO = "El archivo Excel no es seguro de leer (macros, vínculos externos o tamaño excesivo)."
MENSAJE_XLSX_ILEGIBLE = "No se pudo leer el archivo Excel; revise que sea un .xlsx válido."


# --- MODELS ---------------------------------------------------------------

# An unreadable file error whose message is shown to the user.
class ArchivoInvalido(ValueError):
    pass


# --- HELPERS --------------------------------------------------------------

# Checks the extension and size before parsing and returns the lowercase extension.
def validar_archivo(nombre_archivo: str, contenido: bytes) -> str:
    # 1. Look at the name only, so a path like "../x.csv" cannot change the check.
    extension = PurePath(str(nombre_archivo or "")).suffix.lower()
    # 2. Reject anything that is not csv/xlsx before touching the bytes (.xls, .xlsm, .pdf).
    if extension not in EXTENSIONES_ADMITIDAS:
        raise ArchivoInvalido(MENSAJE_FORMATO)
    # 3. Measure the size up front so a huge upload never gets parsed.
    if len(contenido) > MAX_BYTES_ARCHIVO:
        raise ArchivoInvalido(MENSAJE_TAMANO)
    return extension


# Checks row count, column count, and cell length in a parsed table.
def validar_tabla(filas: list[list[str]]) -> None:
    # 1. Rows first, it is the cheapest check.
    if len(filas) > MAX_FILAS:
        raise ArchivoInvalido(MENSAJE_MUCHAS_FILAS)
    for fila in filas:
        # 2. Columns and cell length per row, so one giant cell cannot reach the model or the store.
        if len(fila) > MAX_COLUMNAS:
            raise ArchivoInvalido(MENSAJE_MUCHAS_COLUMNAS)
        if any(len(celda) > MAX_CARACTERES_CELDA for celda in fila):
            raise ArchivoInvalido(MENSAJE_CELDA_LARGA)
