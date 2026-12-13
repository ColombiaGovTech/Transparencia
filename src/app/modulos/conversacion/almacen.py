"""Borradores de conversación en memoria del proceso (issue #23, Parte 1).

SIMULADO: el issue #23 los lleva a tablas propias en la Parte 2 (texto cifrado por campo,
permisos por fila y anulación a las 24 horas sin actividad, CL-8). Mientras tanto viven aquí:
se pierden al reiniciar y nunca crean beneficiario ni negocio. Un candado por conversación
procesa sus mensajes en orden (CL-7) y la clave de idempotencia evita procesar dos veces el
mismo mensaje.
"""

from __future__ import annotations

import copy
import threading
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

MAXIMO_CONVERSACIONES = 2000

_conversaciones: OrderedDict[str, dict[str, Any]] = OrderedDict()
_respuestas: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
MAXIMO_RESPUESTAS = 10000
_candados: dict[str, threading.Lock] = {}
_global = threading.Lock()


def guardar(estado: dict[str, Any]) -> None:
    with _global:
        _conversaciones[estado["id"]] = estado
        _conversaciones.move_to_end(estado["id"])
        while len(_conversaciones) > MAXIMO_CONVERSACIONES:
            viejo, _ = _conversaciones.popitem(last=False)
            _candados.pop(viejo, None)


def leer(conversacion_id: str) -> dict[str, Any] | None:
    with _global:
        estado = _conversaciones.get(conversacion_id)
        return copy.deepcopy(estado) if estado is not None else None


def existe(conversacion_id: str) -> bool:
    with _global:
        return conversacion_id in _conversaciones


@contextmanager
def en_orden(conversacion_id: str) -> Iterator[None]:
    """Candado de la conversación. Solo se crea para una que existe (no crece con ids inventados)."""
    with _global:
        candado = _candados.setdefault(conversacion_id, threading.Lock()) if conversacion_id in _conversaciones else threading.Lock()
    with candado:
        yield


def respuesta_previa(conversacion_id: str, clave: str | None) -> dict[str, Any] | None:
    if not clave:
        return None
    with _global:
        previa = _respuestas.get((conversacion_id, clave))
        return copy.deepcopy(previa) if previa is not None else None


def recordar_respuesta(conversacion_id: str, clave: str | None, respuesta: dict[str, Any]) -> None:
    if clave:
        with _global:
            _respuestas[(conversacion_id, clave)] = copy.deepcopy(respuesta)
            while len(_respuestas) > MAXIMO_RESPUESTAS:
                _respuestas.popitem(last=False)


def limpiar() -> None:
    """Para las pruebas."""
    with _global:
        _conversaciones.clear()
        _respuestas.clear()
        _candados.clear()
