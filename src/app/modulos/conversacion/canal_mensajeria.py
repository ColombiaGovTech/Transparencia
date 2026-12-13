"""Contrato común para los adaptadores de mensajería externa (ADR 0004, ADR 0014, issue #97).

Permite elegir el canal activo en `appsettings.json` (`conversacion.canal_mensajeria`:
`"telegram"` por defecto, `"whatsapp"` cuando el número de Meta esté aprobado, o `"ninguno"`
para apagar ambos) sin modificar código ni duplicar la lógica del motor conversacional.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from ...nucleo import configuracion as _nucleo

CANAL_DEFECTO = "telegram"
CANALES_MENSAJERIA = ("telegram", "whatsapp")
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
    """Interfaz común que cumplen Telegram y WhatsApp frente al motor conversacional."""

    canal: str

    def activo_para_webhook(self) -> bool: ...

    def secreto_sesion(self) -> str: ...

    def verificar_webhook(self, cuerpo: bytes, cabeceras: Mapping[str, str]) -> bool: ...

    def extraer_entrantes(self, payload: Mapping[str, Any]) -> list[MensajeEntrante]: ...

    def descargar_audio(self, audio_id: str) -> bytes: ...

    def enviar_respuesta(self, remitente: str, texto: str) -> bool: ...


def canal_activo() -> str:
    """Canal configurado en `conversacion.canal_mensajeria` (`'telegram'` si no se fija)."""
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
    """Devuelve el adaptador para `'telegram'` o `'whatsapp'`."""
    from . import telegram, whatsapp

    if canal == "telegram":
        return telegram.AdaptadorTelegram()
    if canal == "whatsapp":
        return whatsapp.AdaptadorWhatsApp()
    raise ValueError(f"Canal de mensajería desconocido: {canal!r}.")


def adaptador_activo() -> AdaptadorMensajeria | None:
    """Devuelve el adaptador del canal seleccionado en configuración, o None si está apagado."""
    activo = canal_activo()
    if activo not in CANALES_MENSAJERIA:
        return None
    return adaptador_por_canal(activo)
