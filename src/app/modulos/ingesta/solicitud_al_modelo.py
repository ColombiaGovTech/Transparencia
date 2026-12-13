"""Frontera con la IA: arma el único texto que podría salir hacia un modelo, sin datos personales."""

from __future__ import annotations

import re

from .formas import forma_de_celda, tiene_forma_de_dato
from .mapeo import CAMPOS_DESTINO, CIUDADES, MUESTRA_DE_FILAS, TIPOS_DE_APOYO

# --- CONSTANTS ------------------------------------------------------------

MAX_CARACTERES_ENCABEZADO = 60
MAX_FILAS_MUESTRA_MODELO = 5
INDICE_PRESENTACION_INICIAL = 1
INDICE_PRIMERA_FILA_MUESTRA = 0
MUESTRA_PARA_EL_MODELO = min(MUESTRA_DE_FILAS, MAX_FILAS_MUESTRA_MODELO)
_PATRON_CARACTERES_DE_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


# --- HELPERS --------------------------------------------------------------

# Sanitizes a header by removing controls, limiting length, and masking data-shaped text.
def _encabezado_seguro(encabezado: str) -> str:
    limpio = _PATRON_CARACTERES_DE_CONTROL.sub(" ", str(encabezado or "")).strip()[:MAX_CARACTERES_ENCABEZADO]
    return forma_de_celda(limpio) if tiene_forma_de_dato(limpio) else limpio


# --- MAIN -----------------------------------------------------------------

# Builds the model request from headers, TRAZA catalogs, and cell shapes only.
def construir_solicitud(encabezados: list[str], filas: list[list[str]]) -> str:
    lineas = [
        "Propón a qué campo de TRAZA corresponde cada columna. Responde solo con el campo o 'sin mapear'.",
        "Campos de TRAZA: " + ", ".join(campo.nombre for campo in CAMPOS_DESTINO),
        "Ciudades de TRAZA: " + ", ".join(CIUDADES),
        "Tipos de apoyo de TRAZA: " + ", ".join(TIPOS_DE_APOYO),
    ]
    for columna, encabezado in enumerate(encabezados):
        # 1. Only the shape of each sample cell goes out (Aaa, 9999999999), never the cell itself.
        formas = [
            forma_de_celda(fila[columna]) for fila in filas[INDICE_PRIMERA_FILA_MUESTRA:MUESTRA_PARA_EL_MODELO] if columna < len(fila)
        ]
        lineas.append(
            f"Columna {columna + INDICE_PRESENTACION_INICIAL}: encabezado «{_encabezado_seguro(encabezado)}»; "
            f"formas: {', '.join(formas)}"
        )
    return "\n".join(lineas)
