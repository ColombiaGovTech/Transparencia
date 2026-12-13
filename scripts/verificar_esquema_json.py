#!/usr/bin/env python3
"""Valida que los JSON de datos simulados usen el esquema registrado.

El registro `app.nucleo.datos.esquema` es la única descripción de columnas que
comparten los módulos, los JSON y las tablas. Este script revisa que cada archivo
declare la tabla correcta y que cada fila tenga exactamente esas columnas, para
que el CI falle antes de intentar crear tablas que no coinciden con los datos.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from app.nucleo.datos import esquema  # noqa: E402


def main() -> int:
    errores: list[str] = []
    total_filas = 0

    for tabla in esquema.TABLAS.values():
        ruta = RAIZ / "src" / "app" / "datos_simulados" / tabla.archivo
        if not ruta.is_file():
            errores.append(f"{tabla.nombre}: falta {ruta.relative_to(RAIZ)}")
            continue

        contenido = json.loads(ruta.read_text(encoding="utf-8"))
        if contenido.get("tabla") != tabla.nombre:
            errores.append(
                f"{tabla.archivo}: campo tabla={contenido.get('tabla')!r}, "
                f"esperado {tabla.nombre!r}"
            )

        filas = contenido.get("filas")
        if not isinstance(filas, list):
            errores.append(f"{tabla.archivo}: falta la lista 'filas'")
            continue

        columnas = set(tabla.nombres)
        for numero, fila in enumerate(filas, start=1):
            if not isinstance(fila, dict):
                errores.append(f"{tabla.archivo}: la fila {numero} no es un objeto")
                continue
            faltan = sorted(columnas - set(fila))
            sobran = sorted(set(fila) - columnas)
            if faltan:
                errores.append(f"{tabla.archivo}: fila {numero}, faltan columnas {faltan}")
            if sobran:
                errores.append(f"{tabla.archivo}: fila {numero}, columnas no declaradas {sobran}")

        total_filas += len(filas)
        print(f"OK {tabla.nombre}: {len(filas)} filas, {len(tabla.nombres)} columnas")

    if errores:
        print("\nErrores de esquema:", file=sys.stderr)
        for error in errores:
            print(f"- {error}", file=sys.stderr)
        return 1

    print(f"\nOK: {len(esquema.TABLAS)} tablas y {total_filas} filas coinciden con el esquema.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
