"""Contrato público del módulo registro (issues 05 a 07)."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ...nucleo.datos.protocolo import Fila, Sesion

ISSUES = (5, 6, 7)


def registrar_negocio(
    sesion: Sesion,
    *,
    beneficiario_id: UUID,
    nombre: str,
    actividad: str | None = None,
    ubicacion: dict[str, Any] | None = None,
) -> Fila:
    """Registra un negocio del beneficiario y le asigna su zona a partir de la ubicación.

    `ubicacion` es un punto GeoJSON. La zona la asigna PostGIS al registrar o importar;
    la ubicación exacta no sale de la base.
    """
    raise NotImplementedError("Lo implementan los issues 5 a 7 (registro).")


def listar_negocios(sesion: Sesion, beneficiario_id: UUID) -> list[Fila]:
    """Negocios vigentes de un beneficiario visibles para la sesión."""
    raise NotImplementedError("Lo implementan los issues 5 a 7 (registro).")


def conteos_por_zona(sesion: Sesion) -> dict[str, int]:
    """Negocios por código de zona, para el observatorio. Cuenta personas distintas por zona."""
    raise NotImplementedError("Lo implementan los issues 5 a 7 (registro).")
