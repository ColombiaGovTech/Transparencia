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
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from ...nucleo import datos, limite
from ...nucleo.claims import ROL_COMERCIANTE, Claims
from ...nucleo.datos.protocolo import Sesion
from ...nucleo.lectura import errores_http
from . import contrato, whatsapp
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


_SESIONES_WHATSAPP: dict[str, tuple[UUID, UUID]] = {}


def _clave_remitente(remitente: str, secreto: str) -> str:
    return hmac.new(secreto.encode("utf-8"), remitente.encode("utf-8"), hashlib.sha256).hexdigest()


@router.get("/whatsapp/webhook", include_in_schema=False)
def whatsapp_verificar(request: Request) -> PlainTextResponse:
    """Verificación del reto de Meta WhatsApp Cloud API (ADR 0004)."""
    token = whatsapp.configuracion_whatsapp().get("verify_token", "").strip()
    if not token:
        raise HTTPException(status_code=503, detail="Canal WhatsApp no configurado.", headers=_SIN_CACHE)
    modo = request.query_params.get("hub.mode", "")
    recibido = request.query_params.get("hub.verify_token", "")
    reto = request.query_params.get("hub.challenge", "")
    if modo == "subscribe" and hmac.compare_digest(recibido, token):
        return PlainTextResponse(reto, headers=_SIN_CACHE)
    raise HTTPException(status_code=403, detail="Token de verificación inválido.", headers=_SIN_CACHE)


@router.post("/whatsapp/webhook", include_in_schema=False)
async def whatsapp_recibir(request: Request, response: Response) -> dict[str, Any]:
    """Recibe eventos de WhatsApp Cloud API verificando firma HMAC-SHA256 e idempotencia."""
    response.headers.update(_SIN_CACHE)
    secreto = whatsapp.configuracion_whatsapp().get("app_secret", "").strip()
    if not secreto:
        raise HTTPException(status_code=503, detail="Canal WhatsApp no configurado.", headers=_SIN_CACHE)
    cuerpo = await request.body()
    if not whatsapp.verificar_firma(cuerpo, request.headers.get("x-hub-signature-256"), secreto):
        raise HTTPException(status_code=403, detail="Firma del webhook inválida.", headers=_SIN_CACHE)
    try:
        payload = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE) from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE)

    mensajes = whatsapp.extraer_mensajes(payload)
    respuestas: list[dict[str, Any]] = []
    for msg in mensajes:
        clave = _clave_remitente(msg.remitente, secreto)
        actual = _SESIONES_WHATSAPP.get(clave)
        usuario_id = actual[0] if actual else uuid4()
        claims = Claims(usuario_id=usuario_id, organizacion_id=None, rol=ROL_COMERCIANTE)
        try:
            with errores_http(), datos.sesion(claims) as s:
                if actual is None:
                    inicio = contrato.iniciar_conversacion(s, canal="whatsapp")
                    cid = UUID(str(inicio["conversacion_id"]))
                    _SESIONES_WHATSAPP[clave] = (usuario_id, cid)
                else:
                    cid = actual[1]
                estado = contrato.procesar_mensaje(
                    s, conversacion_id=cid, texto=msg.texto, clave_idempotencia=msg.message_id,
                )
        except RegistroNoDisponible:
            raise HTTPException(status_code=503, detail=MENSAJE_REGISTRO_NO_DISPONIBLE, headers=_SIN_CACHE) from None
        ultimo = next((m["texto"] for m in reversed(estado.get("mensajes", [])) if m.get("de") == "traza"), "")
        respuestas.append({"message_id": msg.message_id, "fase": estado.get("fase"), "respuesta": ultimo})
    return {"procesados": len(respuestas), "respuestas": respuestas}
