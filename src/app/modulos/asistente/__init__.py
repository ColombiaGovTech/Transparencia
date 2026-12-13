"""Módulo asistente: Don Dato, ayuda por texto y voz según la pantalla (ADR 0015)."""

from __future__ import annotations


def iniciar() -> None:
    """Conecta la fuente de ofertas al arrancar la API: el contrato del módulo `oferta` (ADR 0016).

    `oferta.contrato` expone `listar_ofertas(sesion, filtros)` y `ofertas_posibles_para(sesion,
    negocio_id)`, la misma firma del puerto. Las pruebas pueden fijar `ofertas.OfertasDePrueba()`.
    """
    from ..oferta import contrato as oferta
    from . import ofertas

    ofertas.fijar(oferta)
