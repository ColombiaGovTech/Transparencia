"""Exportación segura de valores importados a CSV (#128, CA-7).

Un valor que llegó en el archivo de una entidad puede empezar por `=`, `+`, `-` o `@`;
si se exporta tal cual, la hoja de cálculo que abra la exportación lo ejecuta como
fórmula. Por eso toda exportación a CSV pasa por `escribir_csv`, que antepone una
comilla simple a esos textos (también al tabulador y al retorno de carro, que algunas
hojas ignoran antes de la fórmula). Los números se escriben como números: un monto
negativo no es una fórmula.

La regla es la de `ingesta/lector_csv.py` (`neutralizar_celda_exportacion`, ya probada en
el #43); el núcleo no puede importar módulos, así que la repite aquí y `test_exportacion.py`
comprueba que las dos dan lo mismo. Esa prueba también recorre `app/` y falla si algún
archivo distinto de este escribe CSV por su cuenta.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Any

PREFIJOS_INYECCION_CSV = ("=", "+", "-", "@", "\t", "\r")


def neutralizar_celda_exportacion(valor: Any) -> str:
    """Antepone una comilla simple si el texto empieza por un prefijo de fórmula; None queda vacío."""
    texto = "" if valor is None else str(valor)
    if texto and texto[0] in PREFIJOS_INYECCION_CSV:
        return "'" + texto
    return texto


def _celda(valor: Any) -> Any:
    if isinstance(valor, bool):
        return neutralizar_celda_exportacion(valor)
    if isinstance(valor, (int, float, Decimal)):
        return valor
    return neutralizar_celda_exportacion(valor)


def escribir_csv(encabezados: Sequence[str], filas: Iterable[Sequence[Any]], *, separador: str = ",") -> str:
    """CSV en texto, con cada celda de texto (encabezados incluidos) neutralizada."""
    salida = io.StringIO()
    escritor = csv.writer(salida, delimiter=separador, lineterminator="\r\n")
    escritor.writerow([neutralizar_celda_exportacion(e) for e in encabezados])
    for fila in filas:
        escritor.writerow([_celda(v) for v in fila])
    return salida.getvalue()
