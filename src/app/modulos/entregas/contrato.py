"""Contrato público del módulo entregas (issues 12 y 13)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from ...nucleo.datos.protocolo import Fila, Sesion

ISSUES = (12, 13)


def crear_jornada(sesion: Sesion, *, programa_id: UUID, zona_codigo: str, nombre: str, fecha: date) -> Fila:
    """Crea una jornada de entregas en una zona."""
    raise NotImplementedError("Lo implementa el issue 12 (entregas).")


def asignar_entregador(sesion: Sesion, entrega_id: UUID, entregador_id: UUID) -> Fila:
    """Asigna el entregador responsable; el estado pasa a 'asignada'."""
    raise NotImplementedError("Lo implementa el issue 12 (entregas).")


def cambiar_estado(sesion: Sesion, entrega_id: UUID, estado_nuevo: str) -> Fila:
    """Agrega un evento al historial y publica `EntregaCambioEstado`. Repetir no duplica."""
    raise NotImplementedError("Lo implementa el issue 13 (entregas).")


def confirmar_con_qr(sesion: Sesion, entrega_id: UUID, codigo_qr: str) -> Fila:
    """Única vía a 'confirmada': el QR debe ser vigente y de esa entrega. Reglas 2 y 3."""
    raise NotImplementedError("Lo implementa el issue 13 (entregas).")
