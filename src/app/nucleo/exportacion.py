"""Exportación segura de valores importados a CSV (#128, CA-7).

Un valor que llegó en el archivo de una entidad puede empezar por `=`, `+`, `-` o `@`;
si se exporta tal cual, la hoja de cálculo que abra la exportación lo ejecuta como
fórmula. Por eso toda exportación a CSV pasa por `escribir_csv`, que antepone una
comilla simple a esos textos. La lista es la de OWASP (CSV Injection, consultada el
2026-12-13): además de `= + - @`, el tabulador, el retorno de carro, el salto de línea
y las variantes de ancho completo (＝ ＋ － ＠). También se mira el primer carácter
después de espacios, espacio duro o BOM, que algunas hojas descartan antes de evaluar.
Los números se escriben como números: un monto negativo no es una fórmula.

Parte de la regla de `ingesta/lector_csv.py` (`neutralizar_celda_exportacion`, probada en
el #43) y la amplía; el núcleo no puede importar módulos, así que la escribe aquí y
`test_exportacion.py` comprueba que todo lo que neutraliza la ingesta también lo
neutraliza el núcleo. Esa prueba recorre además `app/` con el árbol sintáctico y falla si
un archivo fuera de la lista de lectores importa `csv`, usa `to_csv` o responde `text/csv`.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Any

PREFIJOS_INYECCION_CSV = ("=", "+", "-", "@", "\t", "\r", "\n", "\uff1d", "\uff0b", "\uff0d", "\uff20")
_RELLENO_INICIAL = " \u00a0\ufeff"


def neutralizar_celda_exportacion(valor: Any) -> str:
    """Antepone una comilla simple si el texto empieza por un prefijo de fórmula; None queda vacío."""
    texto = "" if valor is None else str(valor)
    inicio = texto.lstrip(_RELLENO_INICIAL)
    if inicio and inicio[0] in PREFIJOS_INYECCION_CSV:
        return "'" + texto
    return texto


def _celda(valor: Any) -> Any:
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
