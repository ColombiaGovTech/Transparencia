"""Datos simulados: lectura, validación y carga a PostgreSQL.

Los archivos de `app/datos_simulados/` son la semilla del backend JSON. Todos son
ficticios y lo dicen en su encabezado. Cada archivo es un objeto con `ficticio`,
`aviso`, `tabla` y `filas`; las filas tienen exactamente las columnas de la tabla
SQL del mismo nombre (ver `esquema.py`). Migrar a PostgreSQL es cargar esos mismos
archivos:

    TRAZA_ADMIN_DATABASE_URL=postgresql://... python -m app.nucleo.datos.semilla
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from . import esquema
from .protocolo import ErrorDeDatos, Fila

DIR_SEMILLA = Path(__file__).resolve().parents[2] / "datos_simulados"


class ErrorDeSemilla(ErrorDeDatos):
    pass


def leer_semilla(directorio: Path = DIR_SEMILLA) -> dict[str, list[Fila]]:
    """Lee y valida todos los archivos. Devuelve tabla -> filas canonizadas, en orden de carga."""
    resultado: dict[str, list[Fila]] = {}
    for t in esquema.TABLAS.values():
        ruta = directorio / t.archivo
        try:
            doc = json.loads(ruta.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise ErrorDeSemilla(f"Falta el archivo de datos simulados {ruta}.") from None
        except json.JSONDecodeError as exc:
            raise ErrorDeSemilla(f"{ruta.name} no es JSON válido: {exc}.") from None
        publico = t.publica and doc.get("ficticio") is False and doc.get("publico") is True
        if (doc.get("ficticio") is not True and not publico) or not doc.get("aviso"):
            raise ErrorDeSemilla(f"{ruta.name} debe declarar ficticio=true (o, si es un catálogo público, publico=true) y llevar su aviso.")
        if doc.get("tabla") != t.nombre or not isinstance(doc.get("filas"), list):
            raise ErrorDeSemilla(f"{ruta.name} debe ser la tabla {t.nombre!r} con una lista de filas.")
        filas: list[Fila] = []
        vistas: set[str] = set()
        for i, cruda in enumerate(doc["filas"]):
            if set(cruda) != set(t.nombres):
                raise ErrorDeSemilla(
                    f"{ruta.name}, fila {i}: las columnas deben ser exactamente las de la tabla "
                    f"{t.nombre} (sobran {sorted(set(cruda) - set(t.nombres))}, "
                    f"faltan {sorted(set(t.nombres) - set(cruda))})."
                )
            try:
                fila = esquema.normalizar_fila(t, cruda, completa=True)
                esquema.verificar_chequeos(t, fila)
            except ErrorDeDatos as exc:
                raise ErrorDeSemilla(f"{ruta.name}, fila {i}: {exc}") from None
            if fila[t.pk] in vistas:
                raise ErrorDeSemilla(f"{ruta.name}: {t.pk} repetido: {fila[t.pk]}.")
            vistas.add(fila[t.pk])
            filas.append(fila)
        resultado[t.nombre] = filas
    _comprobar_referencias(resultado)
    return resultado


def _comprobar_referencias(datos: dict[str, list[Fila]]) -> None:
    claves = {nombre: {f[esquema.TABLAS[nombre].pk] for f in filas} for nombre, filas in datos.items()}
    for t in esquema.TABLAS.values():
        for col in t.columnas:
            if col.referencia is None:
                continue
            for fila in datos[t.nombre]:
                valor = fila[col.nombre]
                if valor is not None and valor not in claves[col.referencia]:
                    raise ErrorDeSemilla(
                        f"{t.archivo}: {col.nombre}={valor} no existe en {col.referencia}."
                    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Carga los datos simulados JSON en PostgreSQL.")
    parser.add_argument("--directorio", type=Path, default=DIR_SEMILLA)
    args = parser.parse_args(argv)
    url = os.environ.get("TRAZA_ADMIN_DATABASE_URL")
    if not url:
        print("Falta la variable TRAZA_ADMIN_DATABASE_URL (credencial del administrador).", file=sys.stderr)
        return 2
    import psycopg

    from .cuentas_ficticias import cuentas_ficticias
    from .postgres_store import cargar_semilla, crear_cuenta_acceso, sin_rls_para_semilla

    datos = leer_semilla(args.directorio)
    # Las cuentas se calculan con las llaves de la configuración activa
    # (APPSETTINGS_PATH): deben ser las mismas de la API que las va a usar.
    cuentas = cuentas_ficticias(args.directorio)
    with psycopg.connect(url) as conn:
        with sin_rls_para_semilla(conn):
            conteo = cargar_semilla(conn, datos)
            with conn.transaction():
                nuevas = sum(crear_cuenta_acceso(conn, **c) is not None for c in cuentas)
    for tabla, n in conteo.items():
        print(f"{tabla:22} {n} nuevas de {len(datos[tabla])}")
    print(f"{'cuenta_acceso':22} {nuevas} nuevas de {len(cuentas)} (solo en entornos ficticios)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
