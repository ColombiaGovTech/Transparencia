"""Contrato público del módulo conciliación (issue 10)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from ...nucleo.datos.protocolo import Fila, Sesion

ISSUE = 10


def buscar_coincidencias(sesion: Sesion, importacion_id: UUID) -> list[Fila]:
    """Compara una importación con el padrón de la entidad y devuelve coincidencias con su banda."""
    raise NotImplementedError("Lo implementa el issue 10 (conciliación).")


def resolver_coincidencia(
    sesion: Sesion, coincidencia_id: UUID, resolucion: Literal["confirmada", "rechazada"]
) -> Fila:
    """Una persona confirma o rechaza. Publica `CoincidenciaResuelta`. Regla 1."""
    raise NotImplementedError("Lo implementa el issue 10 (conciliación).")


def clasificar_cruce(
    sesion: Sesion, tipo_documento: str, numero_documento: str, tipo_apoyo: str
) -> Literal["posible duplicado", "posible complemento"] | None:
    """Devuelve solo la clase del cruce con otras entidades, nunca quién ni qué recibió."""
    raise NotImplementedError("Lo implementa el issue 10 (conciliación).")
