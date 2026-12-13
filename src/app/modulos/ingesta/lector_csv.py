"""Lector de CSV: UTF-8 con o sin BOM, luego Latin-1; separa por coma o punto y coma."""

from __future__ import annotations

import csv
import io

from .limites import MAX_BYTES_ARCHIVO, MAX_FILAS, MENSAJE_TAMANO, ArchivoInvalido, validar_tabla
from .tabla import TablaLeida

# --- CONSTANTS ------------------------------------------------------------

SEPARADORES = (",", ";")
SEPARADOR_POR_DEFECTO = ","
MENSAJE_CSV_ILEGIBLE = "No se pudo leer el archivo CSV; revise su formato."
PREFIJOS_INYECCION_CSV = ("=", "+", "-", "@", "\t", "\r")


def neutralizar_celda_exportacion(valor: str) -> str:
    """Neutraliza prefijos de fórmula (`= + - @`) antes de exportar un valor importado a CSV (#43)."""
    texto = "" if valor is None else str(valor)
    if texto and texto[0] in PREFIJOS_INYECCION_CSV:
        return "'" + texto
    return texto


# --- HELPERS --------------------------------------------------------------

# Decodes UTF-8 bytes, including a BOM, and falls back to Latin-1.
def _decodificar(contenido: bytes) -> str:
    try:
        return contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contenido.decode("latin-1")


# Chooses the delimiter that appears most often in the first non-empty line.
def _elegir_separador(texto: str) -> str:
    primera_linea = next((linea for linea in texto.splitlines() if linea.strip()), "")
    cuentas = {separador: primera_linea.count(separador) for separador in SEPARADORES}
    mejor = max(cuentas, key=lambda separador: cuentas[separador])
    return mejor if cuentas[mejor] else SEPARADOR_POR_DEFECTO


# --- MAIN -----------------------------------------------------------------

# Reads CSV rows as text, so formulas are never evaluated.
def leer_csv(contenido: bytes) -> TablaLeida:
    # 0. Enforce byte limit directly without relying on callers invoking validar_archivo (#43).
    if len(contenido) > MAX_BYTES_ARCHIVO:
        raise ArchivoInvalido(MENSAJE_TAMANO)
    # 1. Decode and pick the separator from the first line.
    texto = _decodificar(contenido)
    lector = csv.reader(io.StringIO(texto, newline=""), delimiter=_elegir_separador(texto))
    filas: list[list[str]] = []
    try:
        for fila in lector:
            # 2. Skip fully empty rows; a stray blank line is not a record.
            if not any(celda.strip() for celda in fila):
                continue
            # 3. Keep every cell as literal text (=, +, -, @ stay text, nothing is evaluated).
            filas.append(list(fila))
            # 4. Stop early on absurd sizes instead of loading the whole file in memory.
            if len(filas) > MAX_FILAS:
                break
    except csv.Error as error:
        raise ArchivoInvalido(MENSAJE_CSV_ILEGIBLE) from error
    # 5. Enforce rows, columns and cell length with the shared limits.
    validar_tabla(filas)
    return TablaLeida(filas=filas)
