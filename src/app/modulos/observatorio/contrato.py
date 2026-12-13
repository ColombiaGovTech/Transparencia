"""Contrato público del módulo observatorio (issue 14).

Las zonas son celdas hexagonales con identificador estable; la geometría no lleva
cifras. Leerlas ya está implementado porque la tabla es del núcleo.
"""

from __future__ import annotations

from typing import Any

from ...nucleo.datos.protocolo import Fila, Sesion

ISSUE = 14


def listar_zonas(sesion: Sesion) -> list[Fila]:
    """Zonas vigentes de la malla, para cualquier sesión autenticada."""
    return sesion.repo("observatorio").listar("zona")


def obtener_zona(sesion: Sesion, codigo: str) -> Fila | None:
    """Una zona por su código estable, o None si no existe o la sesión no puede verla."""
    return sesion.repo("observatorio").obtener("zona", codigo)


def publicar_corte(sesion: Sesion) -> dict[str, Any]:
    """Calcula en la base las cifras por zona con k >= 5 y supresión secundaria, y guarda el corte."""
    raise NotImplementedError("Lo implementa el issue 14 (observatorio).")


def cifras_por_zona(sesion: Sesion) -> list[dict[str, Any]]:
    """Corte público vigente. Nunca incluye datos personales ni coordenadas exactas."""
    raise NotImplementedError("Lo implementa el issue 14 (observatorio).")
