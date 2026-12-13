"""Contrato común para los adaptadores de mensajería externa (ADR 0004, ADR 0014, issue #97).

Permite elegir uno o varios canales activos sin modificar código ni duplicar la lógica del motor
conversacional: `"telegram"` por defecto, `"kapso"` (WhatsApp a través de Kapso, ADR 0023),
`"whatsapp"` (Cloud API directa de Meta) o `"ninguno"` para apagarlos. Para usar varios a la vez,
se separan con comas: `"telegram,kapso"`. La variable de entorno `TRAZA_CANAL_MENSAJERIA` manda
sobre `conversacion.canal_mensajeria` de `appsettings.json`.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from ...nucleo import configuracion as _nucleo

CANAL_DEFECTO = "telegram"
CANALES_MENSAJERIA = ("telegram", "whatsapp")
# Kapso es el proveedor de WhatsApp; `kapso` se conserva como alias técnico.
ALIAS_CANAL = {"kapso": "whatsapp"}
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


def _crudo() -> Any:
    """El valor de `TRAZA_CANAL_MENSAJERIA` o, si no está, de `conversacion.canal_mensajeria`."""
    crudo: Any = os.environ.get(VARIABLE_CANAL, "").strip()
    if not crudo:
        seccion = getattr(_nucleo, "seccion", None)
        conversacion = seccion("conversacion") if callable(seccion) else {}
        crudo = conversacion.get("canal_mensajeria") if isinstance(conversacion, dict) else None
    return crudo


def canales_activos() -> frozenset[str]:
    """Los canales habilitados: uno o varios separados por coma, punto y coma o espacio.

    Sin configuración se mantiene `telegram` por compatibilidad. `ninguno`, `off` o `none`
    apagan todos. Un valor desconocido no enciende nada y no se adivina.
    """
    crudo = _crudo()
    if not isinstance(crudo, str) or not crudo.strip():
        return frozenset({CANAL_DEFECTO})
    valores = {ALIAS_CANAL.get(v, v) for v in re.split(r"[,;\s]+", crudo.strip().lower()) if v}
    if not valores or valores <= CANALES_APAGADOS:
        return frozenset()
    return frozenset(v for v in valores if v in CANALES_MENSAJERIA)


def canal_activo() -> str:
    """Canal principal (`'telegram'` si no se fija) para quien todavía espera uno solo."""
    activos = canales_activos()
    for canal in CANALES_MENSAJERIA:
        if canal in activos:
            return canal
    return "ninguno"


def canal_habilitado(canal: str) -> bool:
    """True si `canal` está entre los activos. Con varios canales, todos reciben su webhook."""
    return ALIAS_CANAL.get(canal, canal) in canales_activos()


def adaptador_por_canal(canal: str) -> AdaptadorMensajeria:
    """Devuelve el adaptador de Telegram o de WhatsApp (Kapso o Meta directa).

    `kapso` sigue aceptándose como alias de WhatsApp. Para WhatsApp se usa Kapso si sus
    credenciales están configuradas; si no, la Cloud API directa de Meta.
    """
    from . import kapso, telegram, whatsapp

    if canal == "telegram":
        return telegram.AdaptadorTelegram()
    if canal == "kapso":
        return kapso.AdaptadorKapso()
    if canal == "whatsapp":
        if kapso.configuracion_kapso().activo:
            return kapso.AdaptadorKapso()
        return whatsapp.AdaptadorWhatsApp()
    raise ValueError(f"Canal de mensajería desconocido: {canal!r}.")


def adaptador_activo() -> AdaptadorMensajeria | None:
    """Devuelve el adaptador del canal seleccionado en configuración, o None si está apagado."""
    activo = canal_activo()
    if activo not in CANALES_MENSAJERIA:
        return None
    return adaptador_por_canal(activo)
