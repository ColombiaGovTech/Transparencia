"""Módulo asistente: Don Dato, ayuda por texto y voz según la pantalla (ADR 0015)."""

from __future__ import annotations


def iniciar() -> None:
    """Conecta la fuente de ofertas al arrancar la API.

    Mientras el módulo `oferta` no esté en `main`, Don Dato usa el doble de prueba con la misma
    firma de su contrato. Cuando llegue, esta función registra `oferta.contrato` y el doble se retira.
    """
    from . import ofertas

    ofertas.fijar(ofertas.OfertasDePrueba())
