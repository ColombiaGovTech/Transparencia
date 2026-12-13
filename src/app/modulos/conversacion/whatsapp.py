"""Adaptador de webhook de WhatsApp Cloud API (ADR 0004, issue #23).

Verifica firma HMAC-SHA256 (`X-Hub-Signature-256`) y extrae mensajes con clave de idempotencia
(`message_id`). Si no hay secreto configurado, el canal queda apagado (ADR 0003).
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Any

from ...nucleo import configuracion as _nucleo


@dataclass(frozen=True)
class MensajeWhatsApp:
    message_id: str
    remitente: str
    texto: str


def configuracion_whatsapp() -> dict[str, str]:
    bloque = _nucleo.seccion("conversacion").get("whatsapp")
    if not isinstance(bloque, dict):
        return {}
    return {k: v for k, v in bloque.items() if isinstance(v, str)}


def verificar_firma(cuerpo: bytes, cabecera_firma: str | None, secreto: str) -> bool:
    """Comprueba `sha256=<hex>` en tiempo constante contra el secreto del webhook."""
    if not secreto or not cabecera_firma or not cabecera_firma.startswith("sha256="):
        return False
    recibida = cabecera_firma[7:].strip().lower()
    esperada = hmac.new(secreto.encode("utf-8"), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(recibida, esperada)


def extraer_mensajes(payload: dict[str, Any]) -> list[MensajeWhatsApp]:
    """Extrae mensajes de texto de un evento estándar de Meta WhatsApp Cloud API."""
    salida: list[MensajeWhatsApp] = []
    for entry in payload.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            valor = change.get("value") if isinstance(change, dict) else None
            if not isinstance(valor, dict):
                continue
            for msg in valor.get("messages") or []:
                if not isinstance(msg, dict) or msg.get("type") != "text":
                    continue
                mid = str(msg.get("id") or "").strip()
                de = str(msg.get("from") or "").strip()
                cuerpo = msg.get("text")
                texto = str(cuerpo.get("body") or "").strip() if isinstance(cuerpo, dict) else ""
                if mid and de and texto:
                    salida.append(MensajeWhatsApp(message_id=mid, remitente=de, texto=texto))
    return salida
