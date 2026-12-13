"""Adaptador de WhatsApp por Kapso (ADR 0004, ADR 0014, ADR 0023).

Kapso expone la WhatsApp Cloud API de Meta detrás de su propia llave (`X-API-Key`) y entrega los
mensajes entrantes por webhook firmado. Se activa con `conversacion.canal_mensajeria = "kapso"`
(o la variable `TRAZA_CANAL_MENSAJERIA=kapso`) sin tocar código.

- Webhook: verifica `X-Webhook-Signature` (HMAC-SHA256 en hexadecimal sobre el cuerpo crudo) en
  tiempo constante. Acepta el evento `whatsapp.message.received` suelto o en lote
  (`X-Webhook-Batch: true`), y extrae texto o nota de voz con clave de idempotencia `message.id`.
- Envío: `POST /{phone_number_id}/messages` con un mensaje de texto. Fuera de la ventana de 24 horas
  WhatsApp lo rechaza; el error se informa sin datos de la persona.
- Audio: `GET /{media_id}` devuelve un `download_url` firmado de Kapso (sin enviarle la llave); el archivo se descarga solo en
  memoria (ADR 0005) y se verifica su tamaño contra el que declara Kapso.
- Si falta la llave, el número o el secreto, el canal queda apagado (ADR 0003). Ningún error ni
  registro expone la llave, el secreto ni el teléfono de la persona.

Configuración: bloque `conversacion.kapso` de appsettings.json (`api_key`, `phone_number_id`,
`webhook_secret`). Cada clave vacía se toma de `KAPSO_API_KEY`, `KAPSO_PHONE_NUMBER_ID` y
`KAPSO_WEBHOOK_SECRET` si existen en el entorno.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from ...nucleo import configuracion as _nucleo
from . import canal_mensajeria
from .capacidades import MAXIMO_BYTES_AUDIO

TransporteHttp = Callable[[str, bytes | None, dict[str, str], float], tuple[int, bytes]]

URL_BASE = "https://api.kapso.ai/meta/whatsapp/v24.0"
URL_PLATAFORMA = "https://api.kapso.ai/platform/v1"
TIMEOUT_SEGUNDOS = 15.0
LIMITE_TEXTO_WHATSAPP = 4096
EVENTO_MENSAJE_RECIBIDO = "whatsapp.message.received"
_ENTORNO = {
    "api_key": "KAPSO_API_KEY",
    "phone_number_id": "KAPSO_PHONE_NUMBER_ID",
    "webhook_secret": "KAPSO_WEBHOOK_SECRET",
}


class ErrorKapso(RuntimeError):
    """Error al invocar Kapso (nunca incluye la llave ni el teléfono en el mensaje)."""


class KapsoNoConfigurado(ErrorKapso):
    """Falta la llave, el número o el secreto de Kapso."""


@dataclass(frozen=True)
class ConfiguracionKapso:
    api_key: str = ""
    phone_number_id: str = ""
    webhook_secret: str = ""

    @property
    def activo(self) -> bool:
        return _es_valor_real(self.api_key) and _es_valor_real(self.phone_number_id)

    @property
    def webhook_activo(self) -> bool:
        return self.activo and _es_valor_real(self.webhook_secret)


@dataclass(frozen=True)
class MensajeKapso:
    message_id: str
    remitente: str
    texto: str = ""
    audio_id: str = ""
    audio_mime: str = "audio/ogg"


def _es_valor_real(valor: str) -> bool:
    limpio = (valor or "").strip()
    if not limpio:
        return False
    return not limpio.lower().startswith(("ejemplo", "example", "changeme", "placeholder", "xxx"))


def configuracion_kapso() -> ConfiguracionKapso:
    """Lee `conversacion.kapso` y completa lo que falte con las variables `KAPSO_*`."""
    seccion = getattr(_nucleo, "seccion", None)
    conversacion = seccion("conversacion") if callable(seccion) else {}
    bloque = conversacion.get("kapso") if isinstance(conversacion, dict) else None
    bloque = bloque if isinstance(bloque, dict) else {}
    valores: dict[str, str] = {}
    for clave, variable in _ENTORNO.items():
        crudo = bloque.get(clave)
        # El CD convierte en número JSON todo secret de solo dígitos (p. ej. phone_number_id).
        if isinstance(crudo, int) and not isinstance(crudo, bool):
            crudo = str(crudo)
        valor = crudo.strip() if isinstance(crudo, str) else ""
        if not valor:
            valor = os.environ.get(variable, "").strip()
        valores[clave] = valor
    return ConfiguracionKapso(**valores)


def _transporte_urllib(
    url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float
) -> tuple[int, bytes]:
    metodo = "POST" if cuerpo is not None else "GET"
    req = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - URL HTTPS fija de Kapso
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read() or b""
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ErrorKapso("No se pudo conectar con Kapso.") from None


def _codigo_error(crudo: bytes) -> str:
    """Código de error de la Cloud API (p. ej. 131047, ventana de 24 horas), sin el mensaje."""
    try:
        datos = json.loads(crudo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    error = datos.get("error") if isinstance(datos, dict) else None
    if isinstance(error, dict) and error.get("code") is not None:
        codigo = str(error.get("code"))
        return "131047, fuera de la ventana de 24 horas" if codigo == "131047" else codigo
    # Kapso responde algunos rechazos propios como texto; solo se reconoce la ventana de 24 horas
    # para no copiar al registro un texto que pudiera traer datos de la persona.
    if isinstance(error, str) and "24-hour" in error:
        return "fuera de la ventana de 24 horas"
    return ""


def _llamar(
    ruta: str,
    *,
    payload: Mapping[str, Any] | None = None,
    consulta: Mapping[str, str] | None = None,
    base: str = URL_BASE,
    config: ConfiguracionKapso | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> Any:
    cfg = config or configuracion_kapso()
    if not cfg.activo:
        raise KapsoNoConfigurado("Canal Kapso no configurado.")
    url = f"{base}/{ruta.lstrip('/')}"
    if consulta:
        url = f"{url}?{urllib.parse.urlencode(dict(consulta))}"
    cabeceras = {"X-API-Key": cfg.api_key, "Accept": "application/json"}
    cuerpo = None
    if payload is not None:
        cuerpo = json.dumps(dict(payload), ensure_ascii=False).encode("utf-8")
        cabeceras["Content-Type"] = "application/json"
    estado, crudo = transporte(url, cuerpo, cabeceras, TIMEOUT_SEGUNDOS)
    if estado < 200 or estado >= 300:
        codigo = _codigo_error(crudo)
        detalle = f" (código {codigo})" if codigo else ""
        raise ErrorKapso(f"Kapso respondió HTTP {estado}{detalle}.")
    try:
        return json.loads(crudo.decode("utf-8")) if crudo else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorKapso("Respuesta ilegible de Kapso.") from None


def verificar_firma(cuerpo: bytes, firma: str | None, secreto: str) -> bool:
    """Comprueba `X-Webhook-Signature` (HMAC-SHA256 hexadecimal del cuerpo crudo) en tiempo constante."""
    if not _es_valor_real(secreto) or not firma:
        return False
    recibida = firma.strip().lower()
    if recibida.startswith("sha256="):
        recibida = recibida[7:]
    esperada = hmac.new(secreto.encode("utf-8"), cuerpo, hashlib.sha256).hexdigest()
    # En bytes: una firma con caracteres no ASCII es simplemente inválida (403), no un error 500.
    return hmac.compare_digest(recibida.encode("utf-8"), esperada.encode("utf-8"))


def _cabecera(cabeceras: Mapping[str, str], nombre: str) -> str:
    for k, v in cabeceras.items():
        if k.lower() == nombre:
            return v or ""
    return ""


def _remitente(evento: Mapping[str, Any]) -> str:
    """Teléfono del remitente; si WhatsApp no lo entrega, su identificador de usuario (BSUID)."""
    msg = evento.get("message")
    conversacion = evento.get("conversation")
    msg = msg if isinstance(msg, Mapping) else {}
    conversacion = conversacion if isinstance(conversacion, Mapping) else {}
    for valor in (
        msg.get("from"),
        conversacion.get("phone_number"),
        msg.get("from_user_id"),
        conversacion.get("business_scoped_user_id"),
    ):
        limpio = str(valor or "").strip()
        if limpio:
            return limpio
    return ""


def _mensaje_de_evento(evento: Mapping[str, Any]) -> MensajeKapso | None:
    msg = evento.get("message")
    if not isinstance(msg, Mapping):
        return None
    meta_kapso = msg.get("kapso")
    if isinstance(meta_kapso, Mapping) and meta_kapso.get("direction") not in (None, "inbound"):
        return None
    mid = str(msg.get("id") or "").strip()
    de = _remitente(evento)
    if not mid or not de:
        return None
    tipo = msg.get("type")
    if tipo == "text":
        cuerpo = msg.get("text")
        texto = str(cuerpo.get("body") or "").strip() if isinstance(cuerpo, Mapping) else ""
        return MensajeKapso(message_id=mid, remitente=de, texto=texto) if texto else None
    if tipo == "audio":
        audio = msg.get("audio")
        audio_id = str(audio.get("id") or "").strip() if isinstance(audio, Mapping) else ""
        mime = str(audio.get("mime_type") or "").strip() if isinstance(audio, Mapping) else ""
        if not audio_id:
            return None
        return MensajeKapso(message_id=mid, remitente=de, audio_id=audio_id, audio_mime=mime or "audio/ogg")
    # Otros tipos (imagen, ubicación, botones): se responde pidiendo texto o voz.
    return MensajeKapso(message_id=mid, remitente=de)


def extraer_mensajes(payload: Mapping[str, Any], evento: str = "") -> list[MensajeKapso]:
    """Extrae los mensajes entrantes de una entrega de Kapso, suelta o en lote.

    `evento` es la cabecera `X-Webhook-Event`; en lote el tipo viaja también en `payload.type`.
    Los eventos de estado (enviado, entregado, leído) y de conversación se ignoran.
    """
    tipo = evento or str(payload.get("type") or "")
    if tipo and tipo != EVENTO_MENSAJE_RECIBIDO:
        return []
    if payload.get("batch") is True or isinstance(payload.get("data"), list):
        eventos = [e for e in payload.get("data") or [] if isinstance(e, Mapping)]
    else:
        eventos = [payload]
    salida: list[MensajeKapso] = []
    for evento_individual in eventos:
        msg = _mensaje_de_evento(evento_individual)
        if msg is not None:
            salida.append(msg)
    return salida


def enviar_texto(
    destino: str,
    texto: str,
    *,
    config: ConfiguracionKapso | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> str:
    """Envía un texto por WhatsApp y devuelve el `wamid` que asigna la Cloud API."""
    cfg = config or configuracion_kapso()
    destino = (destino or "").strip()
    limpio = (texto or "").strip()
    if not destino:
        raise ValueError("Falta el destinatario del mensaje de WhatsApp.")
    if not limpio:
        raise ValueError("El mensaje de WhatsApp no puede estar vacío.")
    if len(limpio) > LIMITE_TEXTO_WHATSAPP:
        limpio = limpio[: LIMITE_TEXTO_WHATSAPP - 1] + "…"
    payload: dict[str, Any] = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "type": "text",
        "text": {"body": limpio, "preview_url": False},
    }
    _destino(payload, destino)
    datos = _llamar(f"{cfg.phone_number_id}/messages", payload=payload, config=cfg, transporte=transporte)
    mensajes = datos.get("messages") if isinstance(datos, dict) else None
    if not isinstance(mensajes, list) or not mensajes or not isinstance(mensajes[0], dict):
        raise ErrorKapso("Kapso no devolvió el identificador del mensaje enviado.")
    return str(mensajes[0].get("id") or "")


def _destino(payload: dict[str, Any], destino: str) -> None:
    """Un teléfono va en `to`; un identificador de usuario (BSUID, p. ej. "US.123…") en `recipient`."""
    if destino.lstrip("+").isdigit():
        payload["to"] = destino.lstrip("+")
    else:
        payload["recipient"] = destino


def subir_medio(
    contenido: bytes,
    tipo_mime: str,
    nombre: str,
    *,
    config: ConfiguracionKapso | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> str:
    """Sube un archivo a WhatsApp (`POST /{phone_number_id}/media`, multipart) y devuelve su id."""
    cfg = config or configuracion_kapso()
    if not cfg.activo:
        raise KapsoNoConfigurado("Canal Kapso no configurado.")
    if not contenido:
        raise ValueError("No hay contenido para subir.")
    limite = "traza" + uuid.uuid4().hex
    partes = [
        f'--{limite}\r\nContent-Disposition: form-data; name="messaging_product"\r\n\r\nwhatsapp\r\n'.encode(),
        f'--{limite}\r\nContent-Disposition: form-data; name="type"\r\n\r\n{tipo_mime}\r\n'.encode(),
        (
            f'--{limite}\r\nContent-Disposition: form-data; name="file"; filename="{nombre}"\r\n'
            f"Content-Type: {tipo_mime}\r\n\r\n"
        ).encode(),
        contenido,
        f"\r\n--{limite}--\r\n".encode(),
    ]
    cabeceras = {
        "X-API-Key": cfg.api_key,
        "Accept": "application/json",
        "Content-Type": f"multipart/form-data; boundary={limite}",
    }
    url = f"{URL_BASE}/{cfg.phone_number_id}/media"
    estado, crudo = transporte(url, b"".join(partes), cabeceras, TIMEOUT_SEGUNDOS)
    if estado < 200 or estado >= 300:
        raise ErrorKapso(f"Kapso respondió HTTP {estado} al subir el audio.")
    try:
        datos = json.loads(crudo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorKapso("Respuesta ilegible de Kapso al subir el audio.") from None
    media_id = str(datos.get("id") or "").strip() if isinstance(datos, dict) else ""
    if not media_id:
        raise ErrorKapso("Kapso no devolvió el id del audio subido.")
    return media_id


def enviar_audio(
    destino: str,
    contenido: bytes,
    *,
    tipo_mime: str = "audio/mpeg",
    config: ConfiguracionKapso | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> str:
    """Sube un audio y lo envía por WhatsApp; devuelve el `wamid`. El audio no se guarda en TRAZA."""
    cfg = config or configuracion_kapso()
    destino = (destino or "").strip()
    if not destino:
        raise ValueError("Falta el destinatario del audio de WhatsApp.")
    extension = "mp3" if "mpeg" in tipo_mime else "ogg"
    media_id = subir_medio(contenido, tipo_mime, f"don-dato.{extension}", config=cfg, transporte=transporte)
    payload: dict[str, Any] = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "type": "audio",
        "audio": {"id": media_id},
    }
    _destino(payload, destino)
    datos = _llamar(f"{cfg.phone_number_id}/messages", payload=payload, config=cfg, transporte=transporte)
    mensajes = datos.get("messages") if isinstance(datos, dict) else None
    if not isinstance(mensajes, list) or not mensajes or not isinstance(mensajes[0], dict):
        raise ErrorKapso("Kapso no devolvió el identificador del audio enviado.")
    return str(mensajes[0].get("id") or "")


def descargar_audio_en_memoria(
    media_id: str,
    *,
    maximo_bytes: int = MAXIMO_BYTES_AUDIO,
    config: ConfiguracionKapso | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> bytes:
    """Descarga una nota de voz solo en memoria y verifica su tamaño contra el declarado (ADR 0005)."""
    cfg = config or configuracion_kapso()
    info = _llamar(
        urllib.parse.quote(media_id.strip(), safe=""),
        consulta={"phone_number_id": cfg.phone_number_id},
        config=cfg,
        transporte=transporte,
    )
    if not isinstance(info, dict):
        raise ErrorKapso("Kapso no devolvió los datos del audio.")
    declarado = str(info.get("file_size") or "").strip()
    if declarado.isdigit() and int(declarado) > maximo_bytes:
        raise ErrorKapso("El audio supera el tamaño máximo permitido.")
    url = str(info.get("download_url") or "").strip()
    # Solo la URL firmada de Kapso: lleva la autorización en el token y no requiere la llave,
    # así la llave del proyecto nunca viaja a otro host ni sigue una redirección.
    if not url.startswith("https://api.kapso.ai/"):
        raise ErrorKapso("Kapso no devolvió una URL de descarga del audio.")
    cabeceras = {"Accept": "application/octet-stream"}
    estado, contenido = transporte(url, None, cabeceras, TIMEOUT_SEGUNDOS)
    if estado != 200:
        raise ErrorKapso(f"Kapso respondió HTTP {estado} al descargar el audio.")
    if len(contenido) > maximo_bytes:
        raise ErrorKapso("El audio supera el tamaño máximo permitido.")
    if declarado.isdigit() and len(contenido) != int(declarado):
        raise ErrorKapso("El audio descargado no tiene el tamaño que declaró Kapso.")
    esperado_sha = str(info.get("sha256") or "").strip().lower()
    if esperado_sha and len(esperado_sha) == 64 and hashlib.sha256(contenido).hexdigest() != esperado_sha:
        raise ErrorKapso("El audio descargado no coincide con su huella.")
    return contenido


def informacion_numero(
    *,
    config: ConfiguracionKapso | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> dict[str, Any]:
    """Datos públicos del número (nombre verificado, calidad). Sirve para probar la llave sin enviar nada."""
    cfg = config or configuracion_kapso()
    datos = _llamar(
        cfg.phone_number_id,
        consulta={"fields": "id,verified_name,display_phone_number,quality_rating"},
        config=cfg,
        transporte=transporte,
    )
    if not isinstance(datos, dict):
        return {}
    return {
        k: datos.get(k)
        for k in ("id", "verified_name", "display_phone_number", "quality_rating")
        if datos.get(k) is not None
    }


def url_webhook(url_api: str) -> str:
    """URL del webhook de Kapso a partir de la URL pública HTTPS de la API (vacío si no es HTTPS)."""
    limpio = (url_api or "").strip().rstrip("/")
    if not limpio.startswith("https://"):
        return ""
    sufijo = "/api/conversacion/kapso/webhook"
    return limpio if limpio.endswith(sufijo) else f"{limpio}{sufijo}"


def listar_webhooks(
    *,
    config: ConfiguracionKapso | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> list[dict[str, Any]]:
    """Webhooks registrados para el número, sin su secreto."""
    cfg = config or configuracion_kapso()
    datos = _llamar(
        f"whatsapp/phone_numbers/{cfg.phone_number_id}/webhooks",
        base=URL_PLATAFORMA,
        config=cfg,
        transporte=transporte,
    )
    lista = datos.get("data") if isinstance(datos, dict) else None
    if not isinstance(lista, list):
        return []
    return [
        {k: w.get(k) for k in ("id", "url", "events", "active", "buffer_enabled") if k in w}
        for w in lista
        if isinstance(w, dict)
    ]


def registrar_webhook(
    url_api: str,
    *,
    config: ConfiguracionKapso | None = None,
    transporte: TransporteHttp = _transporte_urllib,
) -> dict[str, Any]:
    """Registra en Kapso el webhook de mensajes entrantes con el secreto de firma configurado."""
    cfg = config or configuracion_kapso()
    if not cfg.webhook_activo:
        raise KapsoNoConfigurado("Canal Kapso no configurado: falta el secreto del webhook.")
    url = url_webhook(url_api)
    if not url:
        raise ErrorKapso("La URL de la API debe empezar por https://.")
    datos = _llamar(
        f"whatsapp/phone_numbers/{cfg.phone_number_id}/webhooks",
        base=URL_PLATAFORMA,
        payload={
            "whatsapp_webhook": {
                "url": url,
                "secret_key": cfg.webhook_secret,
                "events": [EVENTO_MENSAJE_RECIBIDO],
                "active": True,
            }
        },
        config=cfg,
        transporte=transporte,
    )
    creado = datos.get("data") if isinstance(datos, dict) and isinstance(datos.get("data"), dict) else datos
    return {"url": url, "id": creado.get("id") if isinstance(creado, dict) else None}


class AdaptadorKapso:
    """Implementación de `AdaptadorMensajeria` para WhatsApp a través de Kapso.

    Kapso es el proveedor; el medio es WhatsApp. Se activa con el valor `"kapso"` del selector de
    canal, pero las conversaciones y los registros quedan con canal `"whatsapp"`, el mismo que usa
    la Cloud API directa de Meta, sin cambiar el contrato de registro ni la base.
    """

    canal = "whatsapp"
    seleccion = "whatsapp"

    def __init__(self, config: ConfiguracionKapso | None = None) -> None:
        self._config_fija = config
        self._evento = ""

    def _cfg(self) -> ConfiguracionKapso:
        return self._config_fija if self._config_fija is not None else configuracion_kapso()

    def activo_para_webhook(self) -> bool:
        return canal_mensajeria.canal_habilitado(self.seleccion) and self._cfg().webhook_activo

    def secreto_sesion(self) -> str:
        return self._cfg().webhook_secret

    def verificar_webhook(self, cuerpo: bytes, cabeceras: Mapping[str, str]) -> bool:
        self._evento = _cabecera(cabeceras, "x-webhook-event").strip()
        firma = _cabecera(cabeceras, "x-webhook-signature")
        return verificar_firma(cuerpo, firma, self._cfg().webhook_secret)

    def extraer_entrantes(self, payload: Mapping[str, Any]) -> list[canal_mensajeria.MensajeEntrante]:
        return [
            canal_mensajeria.MensajeEntrante(
                canal=self.canal,
                id_evento=m.message_id,
                remitente=m.remitente,
                texto=m.texto,
                audio_id=m.audio_id,
                audio_mime=m.audio_mime,
            )
            for m in extraer_mensajes(payload, self._evento)
        ]

    def descargar_audio(self, audio_id: str) -> bytes:
        return descargar_audio_en_memoria(audio_id, config=self._cfg())

    def enviar_respuesta(self, remitente: str, texto: str) -> bool:
        enviar_texto(remitente, texto, config=self._cfg())
        return True

    def enviar_audio(self, remitente: str, audio: bytes, tipo_mime: str = "audio/mpeg") -> bool:
        enviar_audio(remitente, audio, tipo_mime=tipo_mime, config=self._cfg())
        return True
