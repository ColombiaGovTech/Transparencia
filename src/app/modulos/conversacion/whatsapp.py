"""Adaptador de webhook de WhatsApp Cloud API (ADR 0004, ADR 0014, issues #23 y #97).

Se conserva listo y apagado por configuración mientras `conversacion.canal_mensajeria` sea
`"telegram"`. Al aprobarse el número en Meta, basta cambiar `conversacion.canal_mensajeria` a
`"whatsapp"` y cargar sus secrets (`verify_token` y `app_secret`), sin tocar código.

Verifica firma HMAC-SHA256 (`X-Hub-Signature-256`) y extrae mensajes con clave de idempotencia
(`message_id`). Si no hay secreto configurado, el canal queda apagado (ADR 0003).
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ...nucleo import configuracion as _nucleo
from . import canal_mensajeria


@dataclass(frozen=True)
class MensajeWhatsApp:
    message_id: str
    remitente: str
    texto: str


def _es_valor_real(valor: str) -> bool:
    limpio = (valor or "").strip()
    if not limpio:
        return False
    return not limpio.lower().startswith(("ejemplo", "example", "changeme", "placeholder", "xxx"))


def configuracion_whatsapp() -> dict[str, str]:
    seccion = getattr(_nucleo, "seccion", None)
    conversacion = seccion("conversacion") if callable(seccion) else {}
    bloque = conversacion.get("whatsapp") if isinstance(conversacion, dict) else None
    if not isinstance(bloque, dict):
        return {}
    return {k: v.strip() for k, v in bloque.items() if isinstance(v, str)}


def verificar_firma(cuerpo: bytes, cabecera_firma: str | None, secreto: str) -> bool:
    """Comprueba `sha256=<hex>` en tiempo constante contra el secreto del webhook."""
    if not _es_valor_real(secreto) or not cabecera_firma or not cabecera_firma.startswith("sha256="):
        return False
    recibida = cabecera_firma[7:].strip().lower()
    esperada = hmac.new(secreto.encode("utf-8"), cuerpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(recibida.encode("utf-8"), esperada.encode("utf-8"))


def extraer_mensajes(payload: Mapping[str, Any]) -> list[MensajeWhatsApp]:
    """Extrae mensajes de texto de un evento estándar de Meta WhatsApp Cloud API."""
    salida: list[MensajeWhatsApp] = []
    for entry in payload.get("entry") or []:
        if not isinstance(entry, Mapping):
            continue
        for change in entry.get("changes") or []:
            valor = change.get("value") if isinstance(change, Mapping) else None
            if not isinstance(valor, Mapping):
                continue
            for msg in valor.get("messages") or []:
                if not isinstance(msg, Mapping) or msg.get("type") != "text":
                    continue
                mid = str(msg.get("id") or "").strip()
                de = str(msg.get("from") or "").strip()
                cuerpo = msg.get("text")
                texto = str(cuerpo.get("body") or "").strip() if isinstance(cuerpo, Mapping) else ""
                if mid and de and texto:
                    salida.append(MensajeWhatsApp(message_id=mid, remitente=de, texto=texto))
    return salida


class AdaptadorWhatsApp:
    """Implementación de `AdaptadorMensajeria` para Meta WhatsApp Cloud API."""

    canal = "whatsapp"

    def __init__(self, config: dict[str, str] | None = None) -> None:
        self._config_fija = config

    def _cfg(self) -> dict[str, str]:
        return self._config_fija if self._config_fija is not None else configuracion_whatsapp()

    def activo_para_webhook(self) -> bool:
        # Si Kapso está configurado, él es el proveedor de WhatsApp; la Cloud API directa no
        # debe procesar el mismo mensaje.
        from . import kapso

        return (
            canal_mensajeria.canal_habilitado(self.canal)
            and not kapso.configuracion_kapso().activo
            and _es_valor_real(self._cfg().get("app_secret", ""))
        )

    def activo_para_verificacion(self) -> bool:
        from . import kapso

        return (
            canal_mensajeria.canal_habilitado(self.canal)
            and not kapso.configuracion_kapso().activo
            and _es_valor_real(self._cfg().get("verify_token", ""))
        )

    def secreto_sesion(self) -> str:
        return self._cfg().get("app_secret", "")

    def verificar_webhook(self, cuerpo: bytes, cabeceras: Mapping[str, str]) -> bool:
        firma = None
        for k, v in cabeceras.items():
            if k.lower() == "x-hub-signature-256":
                firma = v
                break
        return verificar_firma(cuerpo, firma, self._cfg().get("app_secret", ""))

    def extraer_entrantes(self, payload: Mapping[str, Any]) -> list[canal_mensajeria.MensajeEntrante]:
        return [
            canal_mensajeria.MensajeEntrante(
                canal=self.canal,
                id_evento=m.message_id,
                remitente=m.remitente,
                texto=m.texto,
            )
            for m in extraer_mensajes(payload)
        ]

    def descargar_audio(self, audio_id: str) -> bytes:
        raise NotImplementedError("La descarga de audio por WhatsApp se habilita al aprobar el número.")

    def enviar_respuesta(self, remitente: str, texto: str) -> bool:
        # El webhook actual de WhatsApp devuelve la respuesta en su cuerpo JSON;
        # el envío proactivo saliente se activa cuando el número de Meta esté aprobado.
        return False
