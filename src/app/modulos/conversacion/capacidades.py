"""Transcripción y extracción detrás de una interfaz por capacidad (ADR 0005 y 0011, issue #23).

El motor del chat solo conoce estas interfaces. La implementación real de cada proveedor se
registra al arrancar si su llave existe; sin llave, la capacidad queda apagada y el chat pide
los campos uno a uno (CA-13, CA-14). Las pruebas registran dobles (CA-11).

El audio se recibe en bytes y se procesa en memoria: ni el motor ni estas interfaces lo escriben
en disco, en la base ni en los registros de la aplicación (CA-9).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

log = logging.getLogger("traza.conversacion")

# Formatos que graba un navegador (MediaRecorder) o que envía WhatsApp (OGG con Opus).
TIPOS_DE_AUDIO = frozenset({"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/aac"})
MAXIMO_BYTES_AUDIO = 2 * 1024 * 1024  # una nota de voz de 60 s en Opus pesa del orden de 0,5 MB
INTENTOS_TRANSCRIPCION = 3
ESPERA_BASE_SEGUNDOS = 0.5


class FalloDelProveedor(RuntimeError):
    """El proveedor no respondió o respondió con error. El mensaje no lleva contenido del usuario."""


class AudioNoAdmitido(ValueError):
    """Audio vacío, demasiado grande o de un formato que no se admite (CL-2)."""


@dataclass(frozen=True)
class Transcripcion:
    texto: str
    duracion_segundos: float | None = None


class Transcriptor(Protocol):
    """Recibe el audio en bytes, su tipo MIME y la localización, y devuelve texto (CA-11)."""

    proveedor: str

    def transcribir(self, audio: bytes, tipo_mime: str, localizacion: str) -> Transcripcion: ...


@dataclass(frozen=True)
class Extraccion:
    """Sugerencias por campo; un campo ausente es un campo sin dato, nunca uno supuesto (CA-3)."""

    campos: Mapping[str, Any]
    inference_geo: str | None = None  # `usage.inference_geo` de la respuesta, si el proveedor lo da (CA-26)


class Extractor(Protocol):
    """Recibe texto YA FILTRADO (sin documento, teléfono ni clave) y el catálogo de valores admitidos."""

    proveedor: str

    def extraer(self, texto: str, catalogo: Mapping[str, Any]) -> Extraccion: ...


# ------------------------------------------------------------------ registro de capacidades

class Sintetizador(Protocol):
    """Recibe un texto ya curado y devuelve el audio (MP3) con la voz configurada (ADR 0015)."""

    proveedor: str

    def sintetizar(self, texto: str) -> bytes: ...


@dataclass
class _Activas:
    transcriptor: Transcriptor | None = None
    extractor: Extractor | None = None
    sintetizador: Sintetizador | None = None


_ACTIVAS = _Activas()


def fijar(
    *, transcriptor: Transcriptor | None = None, extractor: Extractor | None = None,
    sintetizador: Sintetizador | None = None,
) -> None:
    """Registra las implementaciones activas (al arrancar, o un doble en las pruebas)."""
    _ACTIVAS.transcriptor = transcriptor
    _ACTIVAS.extractor = extractor
    _ACTIVAS.sintetizador = sintetizador


def transcriptor() -> Transcriptor | None:
    return _ACTIVAS.transcriptor


def extractor() -> Extractor | None:
    return _ACTIVAS.extractor


def sintetizador() -> Sintetizador | None:
    return _ACTIVAS.sintetizador


def validar_audio(audio: bytes | None, tipo_mime: str | None) -> str:
    """Devuelve el tipo MIME base o lanza AudioNoAdmitido con un texto para el comerciante."""
    if not audio:
        raise AudioNoAdmitido("El audio llegó vacío. Grábelo de nuevo o escriba su respuesta.")
    if len(audio) > MAXIMO_BYTES_AUDIO:
        raise AudioNoAdmitido("El audio es demasiado largo. Envíe una nota de menos de un minuto o escriba su respuesta.")
    base = (tipo_mime or "").split(";")[0].strip().lower()
    if base not in TIPOS_DE_AUDIO:
        raise AudioNoAdmitido("Ese formato de audio no se puede procesar. Escriba su respuesta, por favor.")
    return base


def transcribir_con_reintentos(
    t: Transcriptor,
    audio: bytes,
    tipo_mime: str,
    localizacion: str,
    *,
    intentos: int = INTENTOS_TRANSCRIPCION,
    espera_base: float = ESPERA_BASE_SEGUNDOS,
    dormir: Callable[[float], None] | None = None,
) -> Transcripcion:
    """Reintenta con espera creciente (0,5 s, 1 s, 2 s…) y, si el fallo sigue, lanza FalloDelProveedor (CA-10)."""
    ultimo: Exception | None = None
    for intento in range(intentos):
        try:
            return t.transcribir(audio, tipo_mime, localizacion)
        except AudioNoAdmitido:
            raise
        except Exception as exc:  # noqa: BLE001 - cualquier fallo del proveedor se reintenta
            ultimo = exc
            log.warning("Transcripción fallida (intento %d de %d, proveedor %s): %s", intento + 1, intentos, t.proveedor, type(exc).__name__)
            if intento + 1 < intentos:
                (dormir or time.sleep)(espera_base * (2**intento))
    raise FalloDelProveedor(f"{t.proveedor} no respondió tras {intentos} intentos.") from ultimo


# ------------------------------------------------------------------ dobles para pruebas y demostración

@dataclass
class TranscriptorDePrueba:
    """Devuelve el texto que se le asigne a cada audio (por sus bytes); sirve de doble (CA-11)."""

    textos: dict[bytes, str] = field(default_factory=dict)
    proveedor: str = "Transcriptor de prueba"
    fallos_restantes: int = 0
    recibidos: list[tuple[int, str, str]] = field(default_factory=list)  # (bytes, tipo, localización): nunca el audio

    def transcribir(self, audio: bytes, tipo_mime: str, localizacion: str) -> Transcripcion:
        self.recibidos.append((len(audio), tipo_mime, localizacion))
        if self.fallos_restantes > 0:
            self.fallos_restantes -= 1
            raise FalloDelProveedor("fallo simulado")
        return Transcripcion(texto=self.textos.get(audio, ""), duracion_segundos=round(len(audio) / 16000, 2))


@dataclass
class ExtractorDePrueba:
    """Devuelve las sugerencias que se le asignen y guarda los textos que recibió (para CA-12)."""

    respuestas: dict[str, dict[str, Any]] = field(default_factory=dict)
    por_defecto: dict[str, Any] = field(default_factory=dict)
    proveedor: str = "Extractor de prueba"
    falla: bool = False
    recibidos: list[str] = field(default_factory=list)
    respuesta_libre: str = ""
    recibidos_libres: list[tuple[str, str]] = field(default_factory=list)

    def extraer(self, texto: str, catalogo: Mapping[str, Any]) -> Extraccion:
        self.recibidos.append(texto)
        if self.falla:
            raise FalloDelProveedor("fallo simulado")
        for clave, campos in self.respuestas.items():
            if clave in texto:
                return Extraccion(campos=campos, inference_geo="us")
        return Extraccion(campos=self.por_defecto, inference_geo="us")

    def responder(self, pregunta: str, contexto: str) -> str:
        self.recibidos_libres.append((pregunta, contexto))
        if self.falla:
            raise FalloDelProveedor("fallo simulado")
        return self.respuesta_libre


@dataclass
class SintetizadorDePrueba:
    """Devuelve bytes fijos por texto y guarda los textos que recibió (para probar que solo sale texto curado)."""

    proveedor: str = "Sintetizador de prueba"
    falla: bool = False
    recibidos: list[str] = field(default_factory=list)

    def sintetizar(self, texto: str) -> bytes:
        self.recibidos.append(texto)
        if self.falla:
            raise FalloDelProveedor("fallo simulado")
        return b"ID3" + texto.encode("utf-8")[:32]
