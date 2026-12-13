"""Eventos internos síncronos: publicar y suscribir dentro del proceso.

Un evento se publica dentro de la misma transacción que el cambio que lo origina,
así que `publicar` recibe la sesión de datos y la pasa a cada manejador. Si un
manejador falla, la excepción llega a quien publicó y su transacción se revierte.
Cuando un evento afecta a muchos beneficiarios, el manejador encola el recálculo
para el proceso trabajador en vez de hacerlo en línea.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True, slots=True, kw_only=True)
class Evento:
    """Base de todos los eventos. Suscribirse a `Evento` recibe todos."""

    ocurrido_en: datetime = field(default_factory=_ahora)


@dataclass(frozen=True, slots=True, kw_only=True)
class BeneficiarioRegistrado(Evento):
    beneficiario_id: UUID
    organizacion_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportacionGuardada(Evento):
    importacion_id: UUID
    organizacion_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class CoincidenciaResuelta(Evento):
    coincidencia_id: UUID
    organizacion_id: UUID
    resolucion: Literal["confirmada", "rechazada"]


@dataclass(frozen=True, slots=True, kw_only=True)
class EntregaCambioEstado(Evento):
    entrega_id: UUID
    organizacion_id: UUID
    estado_anterior: str | None
    estado_nuevo: str


# `sesion` es la sesión de datos abierta por quien publica (ver nucleo.datos).
Manejador = Callable[[Any, Any], None]

_lock = threading.Lock()
_suscripciones: list[tuple[type[Evento], Manejador]] = []


def suscribir(tipo: type[Evento], manejador: Manejador) -> Callable[[], None]:
    """Registra `manejador(evento, sesion)` para `tipo` y sus subclases.

    Es idempotente: suscribir dos veces el mismo par no lo duplica. Devuelve una
    función que cancela la suscripción.
    """
    par = (tipo, manejador)
    with _lock:
        if par not in _suscripciones:
            _suscripciones.append(par)

    def cancelar() -> None:
        with _lock:
            if par in _suscripciones:
                _suscripciones.remove(par)

    return cancelar


def publicar(evento: Evento, sesion: Any = None) -> int:
    """Entrega el evento a sus manejadores, en orden de registro. Devuelve cuántos lo recibieron."""
    with _lock:
        destinatarios = [m for tipo, m in _suscripciones if isinstance(evento, tipo)]
    for manejador in destinatarios:
        manejador(evento, sesion)
    return len(destinatarios)


def limpiar_suscripciones() -> None:
    """Solo para pruebas."""
    with _lock:
        _suscripciones.clear()
