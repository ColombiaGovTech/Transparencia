"""Rutas HTTP de Don Dato, montadas bajo /api/asistente (ADR 0015).

Don Dato atiende con sesión (cookie o sesión simulada, resueltas por `nucleo.sesion`) y también
al visitante sin sesión del observatorio y del registro, con la ayuda pública. Nada se guarda:
cada POST devuelve la respuesta completa y no se cachea. Tope de 60 preguntas por hora por
cliente (CL-4). La nota de voz llega como cuerpo crudo, se lee por partes con tope de tamaño y
nunca se escribe en disco (ADR 0005).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import Response as RespuestaCruda
from pydantic import BaseModel, Field

from ...nucleo import datos, limite
from ...nucleo.claims import ROL_COMERCIANTE, Claims
from ...nucleo.datos.protocolo import Sesion
from ...nucleo.lectura import errores_http
from ...nucleo.sesion import COOKIE_SESION, claims_actuales
from . import contrato

router = APIRouter(tags=["asistente"])

PREGUNTAS_POR_HORA = 60
NOTAS_DE_VOZ_POR_HORA = 20  # cada nota activa el proveedor de transcripción, que se paga
MAXIMO_BYTES_AUDIO = 2 * 1024 * 1024
_SIN_CACHE = {"cache-control": "no-store"}


class _Tope:
    """Ventana deslizante de una hora por cliente."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._eventos: dict[str, deque[float]] = {}

    def permitir(self, cliente: str, maximo: int = PREGUNTAS_POR_HORA) -> bool:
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
TOPE_VOZ = _Tope()


async def _claims(request: Request, response: Response, *, publica: bool = True) -> Claims | None:
    """Claims de la sesión si la petición trae una; None para el visitante sin sesión.

    Una cookie vencida en una consulta pública no corta la ayuda: se atiende como visitante.
    """
    if COOKIE_SESION in request.cookies or request.headers.get("x-traza-rol"):
        try:
            return await claims_actuales(request, response)
        except HTTPException as exc:
            if publica and exc.status_code == 401:
                return None
            raise
    return None


@contextmanager
def _sesion(request: Request, claims: Claims | None, *, contar: bool = True) -> Iterator[Sesion]:
    if contar and not TOPE.permitir(limite.agrupar_cliente(limite.ip_cliente(request))):
        raise HTTPException(
            status_code=429, detail="Hizo muchas preguntas seguidas. Espere un momento e intente de nuevo.",
            headers={**_SIN_CACHE, "retry-after": "60"},
        )
    # El visitante sin sesión usa una sesión de comerciante nuevo, sin organización, como el chat
    # de registro: no ve nada de nadie y solo recibe la ayuda pública (`publico=True`).
    efectivos = claims or Claims(usuario_id=uuid4(), organizacion_id=None, rol=ROL_COMERCIANTE)
    with errores_http(), datos.sesion(efectivos) as s:
        yield s


class Pregunta(BaseModel):
    pantalla: str | None = Field(default=None, max_length=80)
    texto: str = Field(min_length=1, max_length=contrato.MAXIMO_CARACTERES)


@router.get("/bienvenida")
async def bienvenida(request: Request, response: Response, pantalla: str | None = None) -> dict[str, Any]:
    """Saludo, preguntas sugeridas y capacidades de voz para la pantalla (CA-1)."""
    response.headers.update(_SIN_CACHE)
    claims = await _claims(request, response)
    with _sesion(request, claims, contar=False) as s:
        return contrato.bienvenida(s, pantalla=(pantalla or "")[:80], publico=claims is None)


@router.post("/preguntar")
async def preguntar(entrada: Pregunta, request: Request, response: Response) -> dict[str, Any]:
    """Respuesta de Don Dato a una pregunta de texto, según la pantalla y el rol."""
    response.headers.update(_SIN_CACHE)
    claims = await _claims(request, response)
    with _sesion(request, claims) as s:
        return contrato.responder(s, pantalla=entrada.pantalla, texto=entrada.texto, publico=claims is None)


class Hablar(BaseModel):
    pantalla: str | None = Field(default=None, max_length=80)
    tema: str | None = Field(default=None, max_length=40)


@router.post("/hablar")
async def hablar(entrada: Hablar, request: Request, response: Response) -> RespuestaCruda:
    """Audio MP3 del saludo o de un tema curado de la pantalla, con la voz de Don Dato (ADR 0015).

    Solo recibe identificadores, no texto libre: lo que sale hacia el proveedor es siempre ayuda curada.
    """
    claims = await _claims(request, response)
    # No descuenta del tope de preguntas: el texto es curado y su audio queda en caché (costo acotado).
    with _sesion(request, claims, contar=False) as s:
        audio = contrato.hablar(s, pantalla=entrada.pantalla, tema=entrada.tema, publico=claims is None)
    return RespuestaCruda(content=audio, media_type="audio/mpeg", headers={"cache-control": "no-store"})


@router.post("/voz")
async def voz(request: Request, response: Response) -> dict[str, Any]:
    """Nota de voz (Content-Type: audio/...) a texto; la interfaz la envía luego como pregunta (CA-8)."""
    response.headers.update(_SIN_CACHE)
    claims = await _claims(request, response)
    if claims is not None and claims.rol != ROL_COMERCIANTE:
        raise HTTPException(status_code=403, detail=contrato.NO_ATIENDE, headers=_SIN_CACHE)
    # El tope de voz se cuenta antes de leer el cuerpo: una nota rechazada no consume ancho de banda.
    if not TOPE_VOZ.permitir(limite.agrupar_cliente(limite.ip_cliente(request)), NOTAS_DE_VOZ_POR_HORA):
        raise HTTPException(
            status_code=429, detail="Envió muchas notas de voz seguidas. Escriba su pregunta o espere un momento.",
            headers={**_SIN_CACHE, "retry-after": "60"},
        )
    partes: list[bytes] = []
    total = 0
    async for parte in request.stream():
        total += len(parte)
        if total > MAXIMO_BYTES_AUDIO:
            partes = [b"\0" * (MAXIMO_BYTES_AUDIO + 1)]  # basta para que el contrato lo rechace por tamaño
            break
        partes.append(parte)
    with _sesion(request, claims) as s:
        return contrato.transcribir_pregunta(
            s, audio=b"".join(partes), tipo_mime=request.headers.get("content-type"), publico=claims is None,
        )
