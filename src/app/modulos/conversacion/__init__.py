"""Módulo conversacion: registro conversacional del comerciante por chat, con texto y audio."""

from __future__ import annotations


def iniciar() -> None:
    """Registra los proveedores configurados de voz/extracción y el polling local de Telegram si aplica."""
    from . import proveedores, telegram_polling

    proveedores.registrar_proveedores_configurados()
    telegram_polling.iniciar_si_aplica()
