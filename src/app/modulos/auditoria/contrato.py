"""Contrato público del módulo auditoría. Es del núcleo y ya está implementado.

La bitácora solo admite inserciones y encadena el hash de cada fila con el de la
anterior. Cada escritura del repositorio ya queda registrada sola; esto sirve para
los hechos que no son una escritura (consultas a datos personales, confirmaciones).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from ...nucleo.datos.protocolo import Fila, Sesion


def registrar(
    sesion: Sesion,
    accion: str,
    entidad: str,
    entidad_id: UUID | str | None = None,
    detalle: Mapping[str, Any] | None = None,
) -> None:
    """Agrega un hecho. Quién, cuándo y el hash los fija la base, no quien llama.

    `detalle` no lleva datos personales.
    """
    sesion.repo("auditoria").auditar(accion, entidad, entidad_id, detalle)


def consultar(sesion: Sesion) -> list[Fila]:
    """Hechos de la organización de la sesión. Solo los ve un administrador."""
    return sesion.repo("auditoria").listar_auditoria()


def verificar_cadena(sesion: Sesion) -> int | None:
    """Número de la primera fila cuya cadena no cuadra, o None si está íntegra."""
    return sesion.repo("auditoria").verificar_auditoria()
