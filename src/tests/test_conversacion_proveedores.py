"""Pruebas de adaptadores reales de conversación (#23): Azure AI Speech, Anthropic y WhatsApp.

Usan un transporte inyectado en memoria (sin llamadas de red reales) para validar:
- URL de región (`eastus2`) e idioma (`es-CO`) en Azure AI Speech (ADR 0005).
- Extracción JSON estructurada y reporte de `inference_geo` en Anthropic (ADR 0011).
- Apagado automático si falta llave o es llave de ejemplo (ADR 0003).
- Verificación HMAC-SHA256 y extracción de mensajes con `message_id` en WhatsApp (ADR 0004).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import pytest

from app.modulos.conversacion import capacidades, configuracion, proveedores, whatsapp


def test_transcriptor_azure_speech_envia_a_eastus2_y_devuelve_texto():
    captura: dict[str, Any] = {}

    def transporte(url: str, cuerpo: bytes, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        captura.update({"url": url, "cuerpo": cuerpo, "cabeceras": cabeceras, "timeout": timeout})
        return 200, json.dumps({"DisplayText": "Hola, soy Ana Ficticia", "Duration": 25_000_000}).encode("utf-8")

    t = proveedores.TranscriptorAzureSpeech(llave="llave-ficticia", region="eastus2", transporte=transporte)
    res = t.transcribir(b"OggS" + b"\x01" * 64, "audio/ogg; codecs=opus", "es-CO")

    assert res.texto == "Hola, soy Ana Ficticia"
    assert res.duracion_segundos == 2.5
    assert captura["url"].startswith("https://eastus2.stt.speech.microsoft.com/")
    assert "language=es-CO" in captura["url"]
    assert captura["cabeceras"]["Ocp-Apim-Subscription-Key"] == "llave-ficticia"


def test_transcriptor_azure_speech_lanza_fallo_si_http_no_es_200():
    def transporte(_url: str, _cuerpo: bytes, _cabeceras: dict[str, str], _timeout: float) -> tuple[int, bytes]:
        return 503, b"service unavailable"

    t = proveedores.TranscriptorAzureSpeech(llave="llave-ficticia", transporte=transporte)
    with pytest.raises(capacidades.FalloDelProveedor):
        t.transcribir(b"OggS" + b"\x01" * 32, "audio/ogg", "es-CO")


def test_extractor_anthropic_devuelve_campos_y_region_us():
    captura: dict[str, Any] = {}

    def transporte(url: str, cuerpo: bytes, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        captura.update({"url": url, "cuerpo": json.loads(cuerpo.decode("utf-8")), "cabeceras": cabeceras})
        respuesta = {
            "content": [{"type": "text", "text": '{"ciudad": "Cali", "barrio": "San Antonio"}'}],
            "usage": {"inference_geo": "us"},
        }
        return 200, json.dumps(respuesta).encode("utf-8")

    ext = proveedores.ExtractorAnthropic(llave="llave-ficticia", transporte=transporte)
    res = ext.extraer("Tengo una tienda en San Antonio, Cali", {"ciudades": ["Cali", "Pereira"]})

    assert captura["url"] == "https://api.anthropic.com/v1/messages"
    assert captura["cabeceras"]["x-api-key"] == "llave-ficticia"
    assert res.campos == {"ciudad": "Cali", "barrio": "San Antonio"}
    assert res.inference_geo == "us"


def test_registrar_proveedores_apaga_sin_llave_o_con_llave_de_ejemplo(monkeypatch: pytest.MonkeyPatch):
    vacio = configuracion.Proveedor(proveedor="P", pais="Estados Unidos", llave="")
    ejemplo = configuracion.Proveedor(proveedor="P", pais="Estados Unidos", llave="EJEMPLO-INSEGURO-123")
    monkeypatch.setattr(configuracion, "voz", lambda: vacio)
    monkeypatch.setattr(configuracion, "extraccion", lambda: ejemplo)

    proveedores.registrar_proveedores_configurados()
    assert capacidades.transcriptor() is None
    assert capacidades.extractor() is None


def test_registrar_proveedores_activa_cuando_hay_llaves_reales(monkeypatch: pytest.MonkeyPatch):
    voz_ok = configuracion.Proveedor(proveedor="Microsoft (Azure AI Speech)", pais="Estados Unidos", llave="real-voz", region="eastus2")
    ext_ok = configuracion.Proveedor(proveedor="Anthropic", pais="Estados Unidos", llave="real-ext", modelo="claude-haiku-4-5")
    monkeypatch.setattr(configuracion, "voz", lambda: voz_ok)
    monkeypatch.setattr(configuracion, "extraccion", lambda: ext_ok)

    try:
        proveedores.registrar_proveedores_configurados()
        assert isinstance(capacidades.transcriptor(), proveedores.TranscriptorAzureSpeech)
        assert isinstance(capacidades.extractor(), proveedores.ExtractorAnthropic)
    finally:
        capacidades.fijar()


def test_whatsapp_verifica_firma_hmac_sha256_y_extrae_mensajes():
    secreto = "secreto-webhook-ficticio"
    payload = {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {"id": "wamid.123", "from": "573105550101", "type": "text", "text": {"body": "Hola TRAZA"}},
                                {"id": "wamid.124", "from": "573105550101", "type": "image"},
                            ]
                        }
                    }
                ]
            }
        ]
    }
    crudo = json.dumps(payload).encode("utf-8")
    firma = "sha256=" + hmac.new(secreto.encode("utf-8"), crudo, hashlib.sha256).hexdigest()

    assert whatsapp.verificar_firma(crudo, firma, secreto) is True
    assert whatsapp.verificar_firma(crudo, "sha256=0000", secreto) is False
    assert whatsapp.verificar_firma(crudo, None, secreto) is False

    msgs = whatsapp.extraer_mensajes(payload)
    assert len(msgs) == 1
    assert msgs[0].message_id == "wamid.123"
    assert msgs[0].texto == "Hola TRAZA"
