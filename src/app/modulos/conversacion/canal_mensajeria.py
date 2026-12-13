"""Contrato común para los adaptadores de mensajería externa (ADR 0004, ADR 0014, issue #97).

Permite elegir el canal activo sin modificar código ni duplicar la lógica del motor
conversacional: `"telegram"` por defecto, `"kapso"` (WhatsApp a través de Kapso, ADR 0023),
`"whatsapp"` (Cloud API directa de Meta) o `"ninguno"` para apagarlos. La variable de entorno
`TRAZA_CANAL_MENSAJERIA` manda sobre `conversacion.canal_mensajeria` de `appsettings.json`.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from ...nucleo import configuracion as _nucleo

CANAL_DEFECTO = "telegram"
CANALES_MENSAJERIA = ("telegram", "whatsapp", "kapso")
VARIABLE_CANAL = "TRAZA_CANAL_MENSAJERIA"
CANALES_APAGADOS = frozenset({"ninguno", "off", "none"})


@dataclass(frozen=True)
class MensajeEntrante:
    """Evento normalizado que entrega cualquier adaptador de mensajería al motor."""

    canal: str
    id_evento: str
    remitente: str
    texto: str = ""
    audio_id: str = ""
    audio_mime: str = "audio/ogg"
    es_inicio: bool = False


@runtime_checkable
class AdaptadorMensajeria(Protocol):
    """Interfaz común que cumplen Telegram, WhatsApp y Kapso frente al motor conversacional."""

    canal: str

    def activo_para_webhook(self) -> bool: ...

    def secreto_sesion(self) -> str: ...

    def verificar_webhook(self, cuerpo: bytes, cabeceras: Mapping[str, str]) -> bool: ...

    def extraer_entrantes(self, payload: Mapping[str, Any]) -> list[MensajeEntrante]: ...

    def descargar_audio(self, audio_id: str) -> bytes: ...

    def enviar_respuesta(self, remitente: str, texto: str) -> bool: ...


def canal_activo() -> str:
    """Canal de `TRAZA_CANAL_MENSAJERIA` o de `conversacion.canal_mensajeria` (`'telegram'` si no se fija)."""
    crudo: Any = os.environ.get(VARIABLE_CANAL, "").strip()
    if not crudo:
        seccion = getattr(_nucleo, "seccion", None)
        conversacion = seccion("conversacion") if callable(seccion) else {}
        crudo = conversacion.get("canal_mensajeria") if isinstance(conversacion, dict) else None
    if not isinstance(crudo, str) or not crudo.strip():
        return CANAL_DEFECTO
    valor = crudo.strip().lower()
    if valor in CANALES_APAGADOS:
        return "ninguno"
    if valor in CANALES_MENSAJERIA:
        return valor
    return "ninguno"


def adaptador_por_canal(canal: str) -> AdaptadorMensajeria:
    """Devuelve el adaptador para `'telegram'`, `'whatsapp'` o `'kapso'`."""
    from . import kapso, telegram, whatsapp

    if canal == "telegram":
        return telegram.AdaptadorTelegram()
    if canal == "whatsapp":
        return whatsapp.AdaptadorWhatsApp()
    if canal == "kapso":
        return kapso.AdaptadorKapso()
    raise ValueError(f"Canal de mensajería desconocido: {canal!r}.")


def adaptador_activo() -> AdaptadorMensajeria | None:
    """Devuelve el adaptador del canal seleccionado en configuración, o None si está apagado."""
    activo = canal_activo()
    if activo not in CANALES_MENSAJERIA:
        return None
    return adaptador_por_canal(activo)
