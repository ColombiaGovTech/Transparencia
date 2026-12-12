"""Contrato público del módulo puntaje (issue 11)."""

from __future__ import annotations

from uuid import UUID

from ...nucleo.datos.protocolo import Fila, Sesion

ISSUE = 11


def recalcular(sesion: Sesion, beneficiario_id: UUID) -> list[Fila]:
    """Recalcula desde todas las evidencias vigentes; repetir un evento no cambia el resultado."""
    raise NotImplementedError("Lo implementa el issue 11 (puntaje).")


def puntaje_de(sesion: Sesion, beneficiario_id: UUID, tipo_apoyo: str, programa_id: UUID) -> Fila | None:
    """Último puntaje con sus motivos. Solo lo ven las entidades autorizadas."""
    raise NotImplementedError("Lo implementa el issue 11 (puntaje).")


def ordenar_por_puntaje(sesion: Sesion, programa_id: UUID, beneficiario_ids: list[UUID]) -> list[UUID]:
    """Ordena de menor a mayor probabilidad de recepción previa. Ordena, nunca excluye."""
    raise NotImplementedError("Lo implementa el issue 11 (puntaje).")
