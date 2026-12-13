"""Adaptadores reales de transcripción (Azure AI Speech) y extracción (Anthropic Claude) (#23).

Cumplen ADR 0003 (si falta la llave, la capacidad queda apagada), ADR 0005 (Azure AI Speech en
East US 2, audio solo en memoria, sin escribir a disco) y ADR 0011 (Anthropic con inferencia en
Estados Unidos, recibiendo solo texto previamente filtrado sin documento ni clave).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from . import capacidades, configuracion

TransporteHttp = Callable[[str, bytes, dict[str, str], float], tuple[int, bytes]]

TIMEOUT_SEGUNDOS = 15.0
MODELO_ANTHROPIC_DEFECTO = "claude-haiku-4-5"
VERSION_ANTHROPIC = "2023-06-01"


def _transporte_urllib(url: str, cuerpo: bytes, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - URL HTTPS fija del proveedor
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        raise capacidades.FalloDelProveedor(f"HTTP {exc.code} del proveedor externo.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise capacidades.FalloDelProveedor("No se pudo conectar con el proveedor externo.") from exc


@dataclass
class TranscriptorAzureSpeech:
    """Adaptador REST de Azure AI Speech (ADR 0005). Procesa el audio únicamente en memoria."""

    llave: str
    region: str = "eastus2"
    proveedor: str = "Microsoft (Azure AI Speech)"
    transporte: TransporteHttp = _transporte_urllib

    def transcribir(self, audio: bytes, tipo_mime: str, localizacion: str) -> capacidades.Transcripcion:
        base = capacidades.validar_audio(audio, tipo_mime)
        idioma = urllib.parse.quote((localizacion or "es-CO").strip())
        region = (self.region or "eastus2").strip()
        url = (
            f"https://{region}.stt.speech.microsoft.com"
            f"/speech/recognition/conversation/cognitiveservices/v1?language={idioma}"
        )
        cabeceras = {
            "Ocp-Apim-Subscription-Key": self.llave,
            "Content-Type": f"{base}; codecs=audio/pcm" if base == "audio/wav" else base,
            "Accept": "application/json",
        }
        estado, crudo = self.transporte(url, audio, cabeceras, TIMEOUT_SEGUNDOS)
        if estado != 200:
            raise capacidades.FalloDelProveedor(f"Azure AI Speech respondió {estado}.")
        try:
            datos = json.loads(crudo.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise capacidades.FalloDelProveedor("Respuesta ilegible de Azure AI Speech.") from exc
        texto = str(datos.get("DisplayText") or datos.get("Text") or "").strip()
        duracion = datos.get("Duration")
        segundos = round(float(duracion) / 10_000_000.0, 2) if isinstance(duracion, (int, float)) else None
        return capacidades.Transcripcion(texto=texto, duracion_segundos=segundos)


@dataclass
class SintetizadorAzureSpeech:
    """Texto a voz por REST de Azure AI Speech (ADR 0015), tiempo real, MP3.

    Endpoint, cabeceras y formato según https://learn.microsoft.com/en-us/azure/ai-services/speech-service/rest-text-to-speech
    (consultado el 2026-12-13). Microsoft no retiene el texto de la síntesis en tiempo real.
    """

    llave: str
    region: str = "eastus2"
    voz: str = "es-CO-GonzaloNeural"
    proveedor: str = "Microsoft (Azure AI Speech)"
    transporte: TransporteHttp = _transporte_urllib

    def sintetizar(self, texto: str) -> bytes:
        from xml.sax.saxutils import escape, quoteattr

        region = (self.region or "eastus2").strip()
        url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
        ssml = (
            f"<speak version='1.0' xml:lang='es-CO'><voice xml:lang='es-CO' name={quoteattr(self.voz)}>"
            f"{escape(texto)}</voice></speak>"
        )
        cabeceras = {
            "Ocp-Apim-Subscription-Key": self.llave,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3",
            "User-Agent": "traza-don-dato",
        }
        estado, crudo = self.transporte(url, ssml.encode("utf-8"), cabeceras, TIMEOUT_SEGUNDOS)
        if estado != 200 or not crudo:
            raise capacidades.FalloDelProveedor(f"Azure AI Speech respondió {estado}.")
        return crudo


@dataclass
class ExtractorAnthropic:
    """Adaptador REST de Anthropic Messages API (ADR 0011) con inferencia en Estados Unidos."""

    llave: str
    modelo: str = MODELO_ANTHROPIC_DEFECTO
    region: str = "us"
    proveedor: str = "Anthropic"
    transporte: TransporteHttp = _transporte_urllib

    def extraer(self, texto: str, catalogo: Mapping[str, Any]) -> capacidades.Extraccion:
        sistema = (
            "Extrae únicamente los campos declarados explícitamente por el comerciante en formato JSON "
            "sin inventar ningún valor faltante. Nunca inventes ciudad, barrio, afectaciones ni necesidades. "
            "Devuelve solo un objeto JSON válido con las claves encontradas."
        )
        cuerpo = json.dumps(
            {
                "model": self.modelo or MODELO_ANTHROPIC_DEFECTO,
                "max_tokens": 512,
                "temperature": 0,
                "system": sistema,
                "messages": [
                    {
                        "role": "user",
                        "content": (
                            f"Catálogo permitido: {json.dumps(dict(catalogo), ensure_ascii=False)}\n"
                            f"Texto del comerciante: {texto}"
                        ),
                    }
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        cabeceras = {
            "x-api-key": self.llave,
            "anthropic-version": VERSION_ANTHROPIC,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        estado, crudo = self.transporte("https://api.anthropic.com/v1/messages", cuerpo, cabeceras, TIMEOUT_SEGUNDOS)
        if estado != 200:
            raise capacidades.FalloDelProveedor(f"Anthropic respondió {estado}.")
        try:
            datos = json.loads(crudo.decode("utf-8"))
            bloques = datos.get("content") or []
            texto_salida = "".join(str(b.get("text") or "") for b in bloques if isinstance(b, dict)).strip()
            inicio = texto_salida.find("{")
            fin = texto_salida.rfind("}")
            campos = json.loads(texto_salida[inicio : fin + 1]) if inicio != -1 and fin > inicio else {}
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise capacidades.FalloDelProveedor("Respuesta ilegible de Anthropic.") from exc
        if not isinstance(campos, dict):
            campos = {}
        uso = datos.get("usage") if isinstance(datos, dict) else None
        geo = str(uso.get("inference_geo")) if isinstance(uso, dict) and uso.get("inference_geo") else self.region
        return capacidades.Extraccion(campos=campos, inference_geo=geo)

    def responder(self, pregunta: str, contexto: str) -> str:
        """Respuesta libre de Don Dato con el mismo proveedor y la misma llave del chat.

        Recibe solo texto ya filtrado (sin documento, teléfono ni clave) y un contexto de pantalla.
        El modelo no crea ni cambia datos: si no sabe, debe decirlo y sugerir una pregunta.
        """
        sistema = (
            "Eres Don Dato, el asistente de TRAZA. Ayudas a comerciantes afectados por el sismo "
            "en Cali, Pereira y Manizales a usar TRAZA y a entender sus apoyos. "
            "Responde en español de Colombia, claro, cercano y breve: máximo cuatro frases, una idea por frase. "
            "Trata a la persona de usted. Escribe texto plano: sin emojis, sin markdown, sin asteriscos ni viñetas. "
            "Responde solo con la información de TRAZA que viene en el contexto; no supongas quién opera TRAZA, "
            "qué secciones, oficinas, teléfonos o enlaces existen. "
            "No inventes datos personales, montos, fechas, entidades ni estados de entregas. "
            "No pidas documento, celular ni clave. No prometas apoyos ni resultados. "
            "Si la respuesta no está en el contexto o la pregunta no es sobre TRAZA, dilo con amabilidad y sugiere una pregunta."
        )
        cuerpo = json.dumps(
            {
                "model": self.modelo or MODELO_ANTHROPIC_DEFECTO,
                "max_tokens": 400,
                "temperature": 0.2,
                "system": sistema,
                "messages": [
                    {
                        "role": "user",
                        "content": f"Contexto: {contexto}\nPregunta de la persona: {pregunta}",
                    }
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        cabeceras = {
            "x-api-key": self.llave,
            "anthropic-version": VERSION_ANTHROPIC,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        estado, crudo = self.transporte("https://api.anthropic.com/v1/messages", cuerpo, cabeceras, TIMEOUT_SEGUNDOS)
        if estado != 200:
            raise capacidades.FalloDelProveedor(f"Anthropic respondió {estado}.")
        try:
            datos = json.loads(crudo.decode("utf-8"))
            bloques = datos.get("content") or []
            texto = "".join(str(b.get("text") or "") for b in bloques if isinstance(b, dict)).strip()
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise capacidades.FalloDelProveedor("Respuesta ilegible de Anthropic.") from exc
        if not texto:
            raise capacidades.FalloDelProveedor("Anthropic no devolvió texto.")
        return texto


def registrar_proveedores_configurados() -> None:
    """Registra los adaptadores reales solo si tienen llave configurada (ADR 0003)."""
    cfg_voz = configuracion.voz()
    cfg_ext = configuracion.extraccion()
    transcriptor = (
        TranscriptorAzureSpeech(llave=cfg_voz.llave, region=cfg_voz.region or "eastus2", proveedor=cfg_voz.proveedor)
        if cfg_voz.disponible and not cfg_voz.llave.upper().startswith("EJEMPLO-INSEGURO")
        else None
    )
    extractor = (
        ExtractorAnthropic(
            llave=cfg_ext.llave,
            modelo=cfg_ext.modelo or MODELO_ANTHROPIC_DEFECTO,
            region=cfg_ext.region or "us",
            proveedor=cfg_ext.proveedor,
        )
        if cfg_ext.disponible and not cfg_ext.llave.upper().startswith("EJEMPLO-INSEGURO")
        else None
    )
    sintetizador = (
        SintetizadorAzureSpeech(
            llave=cfg_voz.llave, region=cfg_voz.region or "eastus2",
            voz=cfg_voz.voz_sintesis or "es-CO-GonzaloNeural", proveedor=cfg_voz.proveedor,
        )
        if transcriptor is not None
        else None
    )
    capacidades.fijar(transcriptor=transcriptor, extractor=extractor, sintetizador=sintetizador)
