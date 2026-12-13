"""Adaptador de Telegram Bot API (ADR 0004, ADR 0014, issue #97).

- Webhook (staging/producción): verifica `X-Telegram-Bot-Api-Secret-Token` en tiempo constante,
  extrae texto o nota de voz (`voice`) con clave de idempotencia `update_id`, descarga notas de
  voz únicamente en memoria (ADR 0005) y responde mediante `sendMessage`.
- Long polling (solo desarrollo local): lee actualizaciones con `getUpdates` sin túnel ni webhook.
- Si falta `bot_token` (o es de ejemplo), el canal queda apagado (ADR 0003). Ningún error ni
  registro expone el token ni la URL con token.
"""

from __future__ import annotations

import hmac
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ...nucleo import configuracion as _nucleo
from . import canal_mensajeria
from .capacidades import MAXIMO_BYTES_AUDIO

TransporteHttp = Callable[[str, bytes | None, dict[str, str], float], tuple[int, bytes]]

TIMEOUT_SEGUNDOS = 15.0
LIMITE_TEXTO_TELEGRAM = 4000


class ErrorTelegram(RuntimeError):
    """Error al invocar Telegram Bot API (nunca incluye el token en el mensaje)."""


class TelegramNoConfigurado(ErrorTelegram):
    """El token del bot de Telegram no está configurado."""


@dataclass(frozen=True)
class ConfiguracionTelegram:
    bot_token: str = ""
    webhook_secret: str = ""
    polling: bool = False

    @property
    def activo(self) -> bool:
        return _es_valor_real(self.bot_token)

    @property
    def webhook_activo(self) -> bool:
        return _es_valor_real(self.bot_token) and _es_valor_real(self.webhook_secret)

    @property
    def polling_activo(self) -> bool:
        entorno_fn = getattr(_nucleo, "entorno", None)
        entorno = entorno_fn() if callable(entorno_fn) else ""
        return (
            canal_mensajeria.canal_activo() == "telegram"
            and self.activo
            and self.polling
            and entorno == "local"
        )


@dataclass(frozen=True)
class MensajeTelegram:
    update_id: int
    chat_id: str
    texto: str = ""
    voice_file_id: str = ""
    voice_mime: str = "audio/ogg"
    latitud: float | None = None
    longitud: float | None = None


def _es_valor_real(valor: str) -> bool:
    limpio = (valor or "").strip()
    if not limpio:
        return False
    minusculas = limpio.lower()
    return not minusculas.startswith(("ejemplo", "example", "changeme", "placeholder", "xxx"))


def _transporte_urllib(
    url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float
) -> tuple[int, bytes]:
    metodo = "POST" if cuerpo is not None else "GET"
    req = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - URL HTTPS fija de Telegram
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        raise ErrorTelegram(f"Telegram respondió HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ErrorTelegram("No se pudo conectar con Telegram.") from None


def configuracion_telegram() -> ConfiguracionTelegram:
    """Lee `conversacion.telegram` desde `appsettings.json` (apagado si no está configurado)."""
    seccion = getattr(_nucleo, "seccion", None)
    conversacion = seccion("conversacion") if callable(seccion) else {}
    bloque = conversacion.get("telegram") if isinstance(conversacion, dict) else None
    if not isinstance(bloque, dict):
        return ConfiguracionTelegram()
    raw_token = bloque.get("bot_token")
    raw_secret = bloque.get("webhook_secret")
    token = raw_token.strip() if isinstance(raw_token, str) else ""
    secret = raw_secret.strip() if isinstance(raw_secret, str) else ""
    polling = bool(bloque.get("polling", False))
    return ConfiguracionTelegram(
        bot_token=token,
        webhook_secret=secret,
        polling=polling,
    )


def verificar_secreto(cabecera: str | None, secreto: str) -> bool:
    """Comprueba `X-Telegram-Bot-Api-Secret-Token` en tiempo constante."""
    if not _es_valor_real(secreto) or not cabecera:
        return False
    return hmac.compare_digest(cabecera.strip(), secreto.strip())


def extraer_mensaje(actualizacion: Mapping[str, Any]) -> MensajeTelegram | None:
    """Extrae un mensaje de texto, nota de voz o ubicación desde un `Update` de Telegram."""
    raw_id = actualizacion.get("update_id")
    if isinstance(raw_id, bool) or not isinstance(raw_id, int):
        return None
    msg = actualizacion.get("message")
    if not isinstance(msg, Mapping):
        return None
    chat = msg.get("chat")
    if not isinstance(chat, Mapping) or chat.get("id") is None:
        return None
    chat_id = str(chat["id"]).strip()
    if not chat_id:
        return None

    texto = str(msg.get("text") or "").strip()
    voice = msg.get("voice")
    voice_file_id = ""
    voice_mime = "audio/ogg"
    if isinstance(voice, Mapping):
        voice_file_id = str(voice.get("file_id") or "").strip()
        mime = str(voice.get("mime_type") or "").strip()
        if mime:
            voice_mime = mime

    location = msg.get("location")
    latitud: float | None = None
    longitud: float | None = None
    if isinstance(location, Mapping):
        lat, lon = location.get("latitude"), location.get("longitude")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
            latitud, longitud = float(lat), float(lon)

    if not texto and not voice_file_id and latitud is None:
        return None
    return MensajeTelegram(
        update_id=raw_id,
        chat_id=chat_id,
        texto=texto,
        voice_file_id=voice_file_id,
        voice_mime=voice_mime,
        latitud=latitud,
        longitud=longitud,
    )


def _llamar_api(
    metodo: str,
    payload: Mapping[str, Any],
    *,
    config: ConfiguracionTelegram | None = None,
    transporte: TransporteHttp = _transporte_urllib,
    timeout: float = TIMEOUT_SEGUNDOS,
) -> Any:
    cfg = config or configuracion_telegram()
    if not cfg.activo:
        raise TelegramNoConfigurado("Canal Telegram no configurado.")
    url = f"https://api.telegram.org/bot{cfg.bot_token}/{metodo}"
    cuerpo = json.dumps(dict(payload), ensure_ascii=False).encode("utf-8")
    cabeceras = {"Content-Type": "application/json", "Accept": "application/json"}
    estado, crudo = transporte(url, cuerpo, cabeceras, timeout)
    if estado < 200 or estado >= 300:
        raise ErrorTelegram(f"Telegram respondió HTTP {estado}.")
    try:
        datos = json.loads(crudo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorTelegram("Respuesta ilegible de Telegram.") from None
    if not isinstance(datos, dict) or not datos.get("ok"):
        raise ErrorTelegram("Telegram rechazó la solicitud.")
    return datos.get("result")


def enviar_mensaje(
    chat_id: str | int,
    texto: str,
    *,
    config: ConfiguracionTelegram | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> dict[str, Any]:
    """Envía un mensaje de texto a un chat de Telegram mediante `sendMessage`."""
    destino = str(chat_id).strip()
    limpio = (texto or "").strip()
    if not destino:
        raise ValueError("Falta chat_id para enviar el mensaje por Telegram.")
    if not limpio:
        raise ValueError("El mensaje de Telegram no puede estar vacío.")
    if len(limpio) > LIMITE_TEXTO_TELEGRAM:
        limpio = limpio[: LIMITE_TEXTO_TELEGRAM - 1] + "…"
    resultado = _llamar_api(
        "sendMessage",
        {"chat_id": destino, "text": limpio},
        config=config,
        transporte=transporte,
    )
    return resultado if isinstance(resultado, dict) else {"result": resultado}


def descargar_archivo_en_memoria(
    file_id: str,
    *,
    maximo_bytes: int = MAXIMO_BYTES_AUDIO,
    config: ConfiguracionTelegram | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> bytes:
    """Obtiene la ruta de un archivo de Telegram y lo descarga solo en memoria (ADR 0005)."""
    cfg = config or configuracion_telegram()
    if not cfg.activo:
        raise TelegramNoConfigurado("Canal Telegram no configurado.")
    info = _llamar_api("getFile", {"file_id": file_id}, config=cfg, transporte=transporte)
    if not isinstance(info, dict) or not isinstance(info.get("file_path"), str):
        raise ErrorTelegram("Telegram no devolvió la ruta del archivo.")
    tamano = info.get("file_size")
    if isinstance(tamano, int) and tamano > maximo_bytes:
        raise ErrorTelegram("El audio supera el tamaño máximo permitido.")
    ruta = urllib.parse.quote(info["file_path"].lstrip("/"), safe="/")
    url = f"https://api.telegram.org/file/bot{cfg.bot_token}/{ruta}"
    estado, contenido = transporte(url, None, {"Accept": "application/octet-stream"}, TIMEOUT_SEGUNDOS)
    if estado != 200:
        raise ErrorTelegram(f"Telegram respondió HTTP {estado} al descargar el audio.")
    if len(contenido) > maximo_bytes:
        raise ErrorTelegram("El audio supera el tamaño máximo permitido.")
    return contenido


def obtener_actualizaciones(
    *,
    offset: int | None = None,
    timeout: int = 25,
    config: ConfiguracionTelegram | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> list[dict[str, Any]]:
    """Consulta actualizaciones por long polling (`getUpdates`), solo para desarrollo local."""
    payload: dict[str, Any] = {"timeout": max(0, int(timeout)), "allowed_updates": ["message"]}
    if offset is not None:
        payload["offset"] = int(offset)
    resultado = _llamar_api(
        "getUpdates",
        payload,
        config=config,
        transporte=transporte,
        timeout=float(timeout) + 10.0,
    )
    if not isinstance(resultado, list):
        return []
    return [item for item in resultado if isinstance(item, dict)]


def url_webhook(url_api: str) -> str:
    """URL del webhook de Telegram a partir de la URL pública de la API.

    Acepta la raíz (`https://api.arkoiot.com`), una ruta con `/` final o la URL completa.
    Devuelve cadena vacía si la URL no es HTTPS.
    """
    limpio = (url_api or "").strip().rstrip("/")
    if not limpio.startswith("https://"):
        return ""
    sufijo = "/api/conversacion/telegram/webhook"
    if limpio.endswith(sufijo):
        return limpio
    return f"{limpio}{sufijo}"


def _validar_secreto_webhook(secreto: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", secreto or ""):
        raise ErrorTelegram(
            "El secreto del webhook debe tener entre 1 y 256 caracteres: letras, números, guion o guion bajo."
        )


def registrar_webhook(
    url_api: str = "https://api.arkoiot.com",
    *,
    config: ConfiguracionTelegram | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> dict[str, Any]:
    """Apunta el bot a la API desplegada con `setWebhook` (ADR 0014).

    `url_api` es la raíz pública de la API. El `secret_token` sale de
    `conversacion.telegram.webhook_secret`; Telegram lo reenvía en cada actualización y el
    webhook lo valida en tiempo constante. Nunca se imprime el token del bot.
    """
    cfg = config or configuracion_telegram()
    if not cfg.activo:
        raise TelegramNoConfigurado("Canal Telegram no configurado: falta el token del bot.")
    if not _es_valor_real(cfg.webhook_secret):
        raise TelegramNoConfigurado("Canal Telegram no configurado: falta el secreto del webhook.")
    _validar_secreto_webhook(cfg.webhook_secret)
    url = url_webhook(url_api)
    if not url:
        raise ErrorTelegram("La URL de la API debe empezar por https://.")
    resultado = _llamar_api(
        "setWebhook",
        {
            "url": url,
            "secret_token": cfg.webhook_secret,
            "allowed_updates": ["message"],
            "drop_pending_updates": False,
        },
        config=cfg,
        transporte=transporte,
    )
    return {"url": url, "registrado": bool(resultado)}


def informacion_webhook(
    *,
    config: ConfiguracionTelegram | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> dict[str, Any]:
    """Resumen de `getWebhookInfo` sin exponer el token del bot."""
    cfg = config or configuracion_telegram()
    if not cfg.activo:
        raise TelegramNoConfigurado("Canal Telegram no configurado: falta el token del bot.")
    resultado = _llamar_api("getWebhookInfo", {}, config=cfg, transporte=transporte)
    if not isinstance(resultado, dict):
        return {}
    return {
        "url": resultado.get("url") or "",
        "pendientes": resultado.get("pending_update_count", 0),
        "ultimo_error": resultado.get("last_error_message") or "",
        "ultimo_error_en": resultado.get("last_error_date"),
    }


def eliminar_webhook(
    *,
    config: ConfiguracionTelegram | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> None:
    """Desactiva un webhook previo antes de iniciar long polling local."""
    _llamar_api("deleteWebhook", {"drop_pending_updates": False}, config=config, transporte=transporte)


class AdaptadorTelegram:
    """Implementación de `AdaptadorMensajeria` para Telegram Bot API."""

    canal = "telegram"

    def __init__(self, config: ConfiguracionTelegram | None = None) -> None:
        self._config_fija = config

    def _cfg(self) -> ConfiguracionTelegram:
        return self._config_fija if self._config_fija is not None else configuracion_telegram()

    def activo_para_webhook(self) -> bool:
        return canal_mensajeria.canal_activo() == self.canal and self._cfg().webhook_activo

    def secreto_sesion(self) -> str:
        return self._cfg().bot_token

    def verificar_webhook(self, cuerpo: bytes, cabeceras: Mapping[str, str]) -> bool:
        del cuerpo
        secreto_recibido = None
        for k, v in cabeceras.items():
            if k.lower() == "x-telegram-bot-api-secret-token":
                secreto_recibido = v
                break
        return verificar_secreto(secreto_recibido, self._cfg().webhook_secret)

    def extraer_entrantes(self, payload: Mapping[str, Any]) -> list[canal_mensajeria.MensajeEntrante]:
        msg = extraer_mensaje(payload)
        if msg is None:
            return []
        return [
            canal_mensajeria.MensajeEntrante(
                canal=self.canal,
                id_evento=str(msg.update_id),
                remitente=msg.chat_id,
                texto=msg.texto,
                audio_id=msg.voice_file_id,
                audio_mime=msg.voice_mime,
                es_inicio=msg.texto.lower().startswith("/start"),
            )
        ]

    def descargar_audio(self, audio_id: str) -> bytes:
        return descargar_archivo_en_memoria(audio_id, config=self._cfg())

    def enviar_respuesta(self, remitente: str, texto: str) -> bool:
        enviar_mensaje(remitente, texto, config=self._cfg())
        return True
