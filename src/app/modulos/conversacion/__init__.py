"""Módulo conversacion: registro conversacional del comerciante por chat, con texto y audio."""

from __future__ import annotations


def iniciar() -> None:
    """Registra los proveedores configurados de voz y extracción al arrancar la API (ADR 0003)."""
    from . import proveedores

    proveedores.registrar_proveedores_configurados()
