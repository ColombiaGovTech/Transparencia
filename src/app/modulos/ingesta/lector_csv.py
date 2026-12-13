"""Lector de CSV: UTF-8 con o sin BOM, luego Latin-1; separa por coma o punto y coma."""

from __future__ import annotations

import csv
import io

from .limites import MAX_FILAS, ArchivoInvalido, validar_tabla
from .tabla import TablaLeida

# --- CONSTANTS ------------------------------------------------------------

SEPARADORES = (",", ";")
SEPARADOR_POR_DEFECTO = ","
MENSAJE_CSV_ILEGIBLE = "No se pudo leer el archivo CSV; revise su formato."


# --- HELPERS --------------------------------------------------------------

# Decodifica los bytes: UTF-8 (con BOM si lo trae) y, si no encaja, Latin-1.
def _decodificar(contenido: bytes) -> str:
    try:
        return contenido.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contenido.decode("latin-1")


# Elige el separador que más aparece en la primera línea con texto.
def _elegir_separador(texto: str) -> str:
    primera_linea = next((linea for linea in texto.splitlines() if linea.strip()), "")
    cuentas = {separador: primera_linea.count(separador) for separador in SEPARADORES}
    mejor = max(cuentas, key=lambda separador: cuentas[separador])
    return mejor if cuentas[mejor] else SEPARADOR_POR_DEFECTO


# --- MAIN -----------------------------------------------------------------

# Lee un CSV a filas de texto; las celdas siempre son texto, así que una fórmula nunca se evalúa.
def leer_csv(contenido: bytes) -> TablaLeida:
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

