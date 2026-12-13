"""Rutas HTTP del chat de registro (issue #23), montadas bajo /api/conversacion.

El chat lo usa una persona que todavía no tiene cuenta. Si la petición trae la sesión simulada
(cabeceras X-Traza-*), se usa; si no, la conversación corre con una sesión de comerciante nuevo,
igual que el formulario web sin JavaScript, para que el registro confirmado entre al registro
ciudadano (decisión del carril 3 en el PR #65; el #43 tiene pendiente que la identidad salga
solo de `nucleo.sesion`). El identificador de la conversación es aleatorio y viaja en la cabecera
`X-Traza-Conversacion`, nunca en la dirección: así no queda en los registros de acceso del proxy.
No hay lectura por GET; cada POST devuelve el estado completo.

Cada cliente tiene un tope de 60 mensajes por hora (CL-12). Las respuestas no se guardan en caché.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ...nucleo import datos, limite
from ...nucleo.claims import ROL_COMERCIANTE, Claims
from ...nucleo.datos.protocolo import Sesion
from ...nucleo.lectura import errores_http
from . import contrato, telegram
from .capacidades import MAXIMO_BYTES_AUDIO
from .puerta import RegistroNoDisponible

router = APIRouter(tags=["conversacion"])

MENSAJES_POR_HORA = 60
_SIN_CACHE = {"cache-control": "no-store"}
MENSAJE_REGISTRO_NO_DISPONIBLE = "El registro por chat todavía no está disponible. Puede registrarse con el formulario web."


class _Tope:
    """Ventana deslizante de una hora por cliente."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._eventos: dict[str, deque[float]] = {}

    def permitir(self, cliente: str, maximo: int = MENSAJES_POR_HORA) -> bool:
        ahora = time.monotonic()
        with self._lock:
            cola = self._eventos.setdefault(cliente, deque())
            while cola and cola[0] <= ahora - 3600:
                cola.popleft()
            if len(cola) >= maximo:
                return False
            cola.append(ahora)
            return True

    def reiniciar(self) -> None:
        with self._lock:
            self._eventos.clear()


TOPE = _Tope()


def _claims(request: Request) -> Claims:
    cab = request.headers
    usuario, organizacion, rol = cab.get("x-traza-usuario"), cab.get("x-traza-organizacion"), cab.get("x-traza-rol")
    if usuario and rol:
        try:
            return Claims(usuario_id=UUID(usuario), organizacion_id=UUID(organizacion) if organizacion else None, rol=rol)
        except ValueError:
            raise HTTPException(status_code=401, detail="Sesión inválida.", headers=_SIN_CACHE) from None
    return Claims(usuario_id=uuid4(), organizacion_id=None, rol=ROL_COMERCIANTE)


@contextmanager
def _sesion(request: Request, *, contar: bool = True) -> Iterator[Sesion]:
    if contar and not TOPE.permitir(limite.agrupar_cliente(limite.ip_cliente(request))):
        raise HTTPException(
            status_code=429, detail="Envió muchos mensajes seguidos. Espere un momento e intente de nuevo.",
            headers={**_SIN_CACHE, "retry-after": "60"},
        )
    try:
        with errores_http(), datos.sesion(_claims(request)) as s:
            yield s
    except RegistroNoDisponible:
        raise HTTPException(status_code=503, detail=MENSAJE_REGISTRO_NO_DISPONIBLE, headers=_SIN_CACHE) from None


_CONVERSACION = Header(..., alias="X-Traza-Conversacion", description="Identificador de la conversación.")


class Apertura(BaseModel):
    canal: str = "chat"


class Texto(BaseModel):
    texto: str = Field(min_length=1, max_length=2000)


class Aviso(BaseModel):
    acepta: bool


class Campo(BaseModel):
    campo: str = Field(min_length=1, max_length=40)
    valor: str = Field(max_length=500)


class Confirmacion(BaseModel):
    acepta_tratamiento: bool


@router.get("/aviso")
def aviso(request: Request, response: Response) -> dict[str, Any]:
    """El aviso previo armado desde los proveedores configurados y qué capacidades están activas."""
    response.headers.update(_SIN_CACHE)
    with _sesion(request, contar=False) as s:
        return contrato.aviso_previo(s)


@router.post("/conversaciones", status_code=201)
def abrir(entrada: Apertura, request: Request, response: Response) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.iniciar_conversacion(s, canal=entrada.canal)


@router.post("/aviso")
def responder_aviso(entrada: Aviso, request: Request, response: Response, id: UUID = _CONVERSACION) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.responder_aviso(s, conversacion_id=id, acepta=entrada.acepta)


@router.post("/mensajes")
def mensaje(
    entrada: Texto, request: Request, response: Response, id: UUID = _CONVERSACION,
    idempotency_key: str | None = Header(default=None, max_length=100),
) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.procesar_mensaje(s, conversacion_id=id, texto=entrada.texto, clave_idempotencia=idempotency_key)


@router.post("/audio")
async def audio(
    request: Request, response: Response, id: UUID = _CONVERSACION,
    idempotency_key: str | None = Header(default=None, max_length=100),
) -> dict[str, Any]:
    """Nota de voz como cuerpo crudo (Content-Type: audio/...). Se lee por partes en memoria, con
    tope de tamaño, sin multipart: así nunca se vuelca a un archivo temporal (CA-9, ADR 0005)."""
    response.headers.update(_SIN_CACHE)
    partes: list[bytes] = []
    total = 0
    async for parte in request.stream():
        total += len(parte)
        if total > MAXIMO_BYTES_AUDIO:
            partes = [b"\0" * (MAXIMO_BYTES_AUDIO + 1)]  # basta para que el contrato lo rechace por tamaño
            break
        partes.append(parte)
    contenido = b"".join(partes)
    tipo = request.headers.get("content-type")
    with _sesion(request) as s:
        return contrato.procesar_mensaje(s, conversacion_id=id, audio=contenido, tipo_mime=tipo, clave_idempotencia=idempotency_key)


@router.post("/campos")
def campo(entrada: Campo, request: Request, response: Response, id: UUID = _CONVERSACION) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.corregir_campo(s, conversacion_id=id, campo=entrada.campo, valor=entrada.valor)


@router.post("/confirmacion")
def confirmacion(
    entrada: Confirmacion, request: Request, response: Response, id: UUID = _CONVERSACION,
    idempotency_key: str = Header(..., min_length=8, max_length=100),
) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.confirmar(s, conversacion_id=id, acepta_tratamiento=entrada.acepta_tratamiento, clave_idempotencia=idempotency_key)


_TELEGRAM_LOCK = threading.Lock()
_SESIONES_TELEGRAM: dict[str, tuple[UUID, UUID]] = {}
_UPDATES_TELEGRAM_VISTOS: deque[int] = deque(maxlen=5000)


def _clave_chat(chat_id: str, secreto: str) -> str:
    return hmac.new(secreto.encode("utf-8"), chat_id.encode("utf-8"), hashlib.sha256).hexdigest()


def _mensajes_traza_del_turno(estado: dict[str, Any]) -> str:
    """Devuelve las respuestas de TRAZA generadas después del último mensaje del comerciante."""
    mensajes = estado.get("mensajes") or []
    recientes: list[str] = []
    for item in reversed(mensajes):
        if item.get("de") != "traza":
            break
        texto = str(item.get("texto") or "").strip()
        if texto:
            recientes.append(texto)
    return "\n\n".join(reversed(recientes))


def procesar_actualizacion_telegram(
    payload: dict[str, Any],
    *,
    cfg: telegram.ConfiguracionTelegram | None = None,
    enviar: bool = True,
) -> dict[str, Any]:
    """Procesa un `Update` de Telegram (compartido por el webhook y el polling local)."""
    config = cfg or telegram.configuracion_telegram()
    msg = telegram.extraer_mensaje(payload)
    if msg is None:
        return {"procesado": False, "motivo": "sin_mensaje"}

    with _TELEGRAM_LOCK:
        if msg.update_id in _UPDATES_TELEGRAM_VISTOS:
            return {"procesado": False, "motivo": "duplicado", "update_id": msg.update_id}
        clave = _clave_chat(msg.chat_id, config.bot_token)
        actual = _SESIONES_TELEGRAM.get(clave)

    es_start = msg.texto.lower().startswith("/start")
    if es_start or actual is None:
        usuario_id = actual[0] if actual else uuid4()
        claims = Claims(usuario_id=usuario_id, organizacion_id=None, rol=ROL_COMERCIANTE)
        with errores_http(), datos.sesion(claims) as s:
            estado = contrato.iniciar_conversacion(s, canal="telegram")
            cid = UUID(str(estado["conversacion_id"]))
        with _TELEGRAM_LOCK:
            _SESIONES_TELEGRAM[clave] = (usuario_id, cid)
        texto_respuesta = _mensajes_traza_del_turno(estado)
    else:
        usuario_id, cid = actual
        claims = Claims(usuario_id=usuario_id, organizacion_id=None, rol=ROL_COMERCIANTE)
        if msg.voice_file_id:
            try:
                audio_bytes = telegram.descargar_archivo_en_memoria(msg.voice_file_id, config=config)
            except telegram.ErrorTelegram:
                texto_respuesta = "No pudimos leer su nota de voz. Escriba su respuesta o inténtelo de nuevo."
            else:
                with errores_http(), datos.sesion(claims) as s:
                    estado = contrato.procesar_mensaje(
                        s,
                        conversacion_id=cid,
                        audio=audio_bytes,
                        tipo_mime=msg.voice_mime,
                        clave_idempotencia=str(msg.update_id),
                    )
                texto_respuesta = _mensajes_traza_del_turno(estado)
        elif msg.texto:
            with errores_http(), datos.sesion(claims) as s:
                estado = contrato.procesar_mensaje(
                    s,
                    conversacion_id=cid,
                    texto=msg.texto,
                    clave_idempotencia=str(msg.update_id),
                )
            texto_respuesta = _mensajes_traza_del_turno(estado)
        else:
            texto_respuesta = "Por ahora en Telegram recibimos texto o notas de voz. Escriba su respuesta."

    with _TELEGRAM_LOCK:
        _UPDATES_TELEGRAM_VISTOS.append(msg.update_id)

    if enviar and texto_respuesta:
        telegram.enviar_mensaje(msg.chat_id, texto_respuesta, config=config)
    return {"procesado": True, "update_id": msg.update_id, "respuesta": texto_respuesta}


@router.post("/telegram/webhook", include_in_schema=False)
async def telegram_recibir(request: Request, response: Response) -> dict[str, Any]:
    """Recibe actualizaciones de Telegram Bot API validando `X-Telegram-Bot-Api-Secret-Token` (ADR 0014)."""
    response.headers.update(_SIN_CACHE)
    cfg = telegram.configuracion_telegram()
    if not cfg.webhook_activo:
        raise HTTPException(status_code=503, detail="Canal Telegram no configurado.", headers=_SIN_CACHE)

    if not telegram.verificar_secreto(
        request.headers.get("x-telegram-bot-api-secret-token"), cfg.webhook_secret
    ):
        raise HTTPException(status_code=403, detail="Token secreto de webhook inválido.", headers=_SIN_CACHE)

    cuerpo = await request.body()
    try:
        payload = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE) from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE)

    try:
        return procesar_actualizacion_telegram(payload, cfg=cfg, enviar=True)
    except RegistroNoDisponible:
        raise HTTPException(status_code=503, detail=MENSAJE_REGISTRO_NO_DISPONIBLE, headers=_SIN_CACHE) from None
    except telegram.ErrorTelegram:
        raise HTTPException(status_code=502, detail="No se pudo entregar la respuesta en Telegram.", headers=_SIN_CACHE) from None
