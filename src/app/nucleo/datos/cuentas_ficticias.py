"""Cuentas de acceso ficticias de la semilla (`datos_simulados/cuentas_ficticias.json`).

Sus claves son públicas a propósito, así que solo se cargan en un entorno ficticio
(local, pruebas y staging). En production esta función no devuelve nada, con
cualquier backend. El hash y el índice ciego se calculan con las llaves de la
configuración activa: las cuentas sirven con las llaves del entorno que las carga.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .. import configuracion, credenciales, seudonimo
from .semilla import DIR_SEMILLA, ErrorDeSemilla

ARCHIVO = "cuentas_ficticias.json"


def leer_cuentas_ficticias(directorio: Path = DIR_SEMILLA) -> list[dict[str, str]]:
    ruta = directorio / ARCHIVO
    try:
        doc = json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    if doc.get("ficticio") is not True or not doc.get("aviso"):
        raise ErrorDeSemilla(f"{ARCHIVO} debe declarar ficticio=true y llevar su aviso.")
    cuentas = doc.get("cuentas")
    if not isinstance(cuentas, list):
        raise ErrorDeSemilla(f"{ARCHIVO} debe llevar la lista 'cuentas'.")
    for i, c in enumerate(cuentas):
        if set(c) != {"usuario_id", "tipo", "identificador", "clave"}:
            raise ErrorDeSemilla(f"{ARCHIVO}, cuenta {i}: columnas inesperadas.")
        try:
            credenciales.validar_para_tipo(c["tipo"], c["clave"])
        except credenciales.ClaveInvalida as exc:
            raise ErrorDeSemilla(f"{ARCHIVO}, cuenta {i}: {exc}") from None
    return cuentas


def cuentas_ficticias(directorio: Path = DIR_SEMILLA) -> list[dict[str, Any]]:
    """Argumentos de creación de cada cuenta ficticia, o [] fuera de un entorno ficticio."""
    if not configuracion.entorno_ficticio():
        return []
    resultado = []
    for c in leer_cuentas_ficticias(directorio):
        indice, version = seudonimo.indice_ciego(c["tipo"], c["identificador"])
        resultado.append({
            "usuario_id": c["usuario_id"], "tipo": c["tipo"], "indice": indice,
            "version_indice": version, "hash_clave": credenciales.hash_clave(c["clave"]),
        })
    return resultado
