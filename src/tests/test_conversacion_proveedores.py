"""Pruebas de adaptadores reales de conversación (#23, #97): Azure AI Speech, Anthropic y Telegram.

Usan un transporte inyectado en memoria (sin llamadas de red reales) para validar:
- URL de región (`eastus2`) e idioma (`es-CO`) en Azure AI Speech (ADR 0005).
- Extracción JSON estructurada y reporte de `inference_geo` en Anthropic (ADR 0011).
- Apagado automático si falta llave o es llave de ejemplo (ADR 0003).
- Verificación `X-Telegram-Bot-Api-Secret-Token`, extracción de texto y notas de voz,
  descarga de audio en memoria, `sendMessage`, idempotencia por `update_id` y webhook HTTP
  de Telegram Bot API (ADR 0004, ADR 0014).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modulos.conversacion import capacidades, configuracion, proveedores, rutas, telegram


def test_transcriptor_azure_speech_envia_a_eastus2_y_devuelve_texto():
    captura: dict[str, Any] = {}

    def transporte(url: str, cuerpo: bytes, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        captura.update({"url": url, "cuerpo": cuerpo, "cabeceras": cabeceras, "timeout": timeout})
        return 200, json.dumps({"DisplayText": "Hola, soy Ana Ficticia", "Duration": 25_000_000}).encode("utf-8")

    t = proveedores.TranscriptorAzureSpeech(llave="llave-ficticia", region="eastus2", transporte=transporte)
    res = t.transcribir(b"OggS" + b"\x01" * 64, "audio/ogg; codecs=opus", "es-CO")

    assert res.texto == "Hola, soy Ana Ficticia"
    assert res.duracion_segundos == 2.5
    assert "https://eastus2.stt.speech.microsoft.com/" in captura["url"]
    assert "language=es-CO" in captura["url"]
    assert captura["cabeceras"]["Ocp-Apim-Subscription-Key"] == "llave-ficticia"


def test_extractor_anthropic_devuelve_campos_e_inference_geo():
    captura: dict[str, Any] = {}

    def transporte(url: str, cuerpo: bytes, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        captura.update({"url": url, "cuerpo": json.loads(cuerpo.decode("utf-8")), "cabeceras": cabeceras})
        respuesta = {
            "content": [{"type": "text", "text": '{"ciudad": "Cali", "nombre_negocio": "Panaderia La 5ta"}'}],
            "inference_geo": "us",
        }
        return 200, json.dumps(respuesta).encode("utf-8")

    ext = proveedores.ExtractorAnthropic(llave="sk-ant-ficticia", modelo="claude-haiku-4-5", transporte=transporte)
    res = ext.extraer("Tengo Panaderia La 5ta en Cali", {"ciudades": ["Cali", "Pereira"]})

    assert res.campos == {"ciudad": "Cali", "nombre_negocio": "Panaderia La 5ta"}
    assert res.inference_geo == "us"
    assert captura["url"] == "https://api.anthropic.com/v1/messages"
    assert captura["cabeceras"]["x-api-key"] == "sk-ant-ficticia"
    assert captura["cuerpo"]["model"] == "claude-haiku-4-5"


def test_registrar_proveedores_apaga_capacidades_sin_llave_o_con_llave_ejemplo(monkeypatch: pytest.MonkeyPatch):
    voz_vacia = configuracion.Proveedor(proveedor="Microsoft (Azure AI Speech)", pais="Estados Unidos", llave="")
    ext_ejemplo = configuracion.Proveedor(proveedor="Anthropic", pais="Estados Unidos", llave="ejemplo-inseguro")
    monkeypatch.setattr(configuracion, "voz", lambda: voz_vacia)
    monkeypatch.setattr(configuracion, "extraccion", lambda: ext_ejemplo)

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


def test_telegram_verifica_secreto_extrae_texto_y_voz():
    secreto = "secreto-telegram-ficticio"
    assert telegram.verificar_secreto(secreto, secreto) is True
    assert telegram.verificar_secreto("otro", secreto) is False
    assert telegram.verificar_secreto(None, secreto) is False
    assert telegram.verificar_secreto(secreto, "ejemplo-inseguro") is False

    msg_texto = telegram.extraer_mensaje(
        {"update_id": 1001, "message": {"chat": {"id": 55112233}, "text": "Hola TRAZA"}}
    )
    assert msg_texto is not None
    assert msg_texto.update_id == 1001
    assert msg_texto.chat_id == "55112233"
    assert msg_texto.texto == "Hola TRAZA"

    msg_voz = telegram.extraer_mensaje(
        {
            "update_id": 1002,
            "message": {
                "chat": {"id": 55112233},
                "voice": {"file_id": "AwACAgIAAxkBA", "mime_type": "audio/ogg"},
            },
        }
    )
    assert msg_voz is not None
    assert msg_voz.voice_file_id == "AwACAgIAAxkBA"
    assert msg_voz.voice_mime == "audio/ogg"

    assert telegram.extraer_mensaje({"update_id": 1003, "message": {"chat": {"id": 1}}}) is None


def test_telegram_enviar_mensaje_descargar_audio_y_apagado_sin_token():
    with pytest.raises(telegram.TelegramNoConfigurado):
        telegram.enviar_mensaje("55112233", "Hola", config=telegram.ConfiguracionTelegram())

    llamadas: list[dict[str, Any]] = []

    def transporte(url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        llamadas.append({"url": url, "cuerpo": cuerpo, "cabeceras": cabeceras, "timeout": timeout})
        if url.endswith("/sendMessage"):
            return 200, json.dumps({"ok": True, "result": {"message_id": 42}}).encode("utf-8")
        if url.endswith("/getFile"):
            return 200, json.dumps({"ok": True, "result": {"file_path": "voice/file_1.oga", "file_size": 68}}).encode("utf-8")
        if "/file/bot" in url:
            return 200, b"OggS" + b"\x02" * 64
        return 404, b"{}"

    cfg = telegram.ConfiguracionTelegram(bot_token="123456:token-ficticio-bot", webhook_secret="sec-ficticio")
    enviado = telegram.enviar_mensaje("55112233", "Bienvenido a TRAZA", config=cfg, transporte=transporte)
    assert enviado["message_id"] == 42
    assert llamadas[0]["url"] == "https://api.telegram.org/bot123456:token-ficticio-bot/sendMessage"
    assert json.loads(llamadas[0]["cuerpo"].decode("utf-8")) == {"chat_id": "55112233", "text": "Bienvenido a TRAZA"}

    audio = telegram.descargar_archivo_en_memoria("AwACAgIAAxkBA", config=cfg, transporte=transporte)
    assert audio.startswith(b"OggS")


def test_webhook_telegram_http_503_403_200_e_idempotencia(monkeypatch: pytest.MonkeyPatch):
    rutas._SESIONES_TELEGRAM.clear()
    rutas._UPDATES_TELEGRAM_VISTOS.clear()
    cliente = TestClient(app)

    monkeypatch.setattr(telegram, "configuracion_telegram", lambda: telegram.ConfiguracionTelegram())
    r_apagado = cliente.post("/api/conversacion/telegram/webhook", json={"update_id": 1})
    assert r_apagado.status_code == 503

    cfg = telegram.ConfiguracionTelegram(bot_token="123456:token-ficticio", webhook_secret="secreto-webhook-ok")
    monkeypatch.setattr(telegram, "configuracion_telegram", lambda: cfg)

    enviados: list[tuple[str, str]] = []
    monkeypatch.setattr(
        telegram,
        "enviar_mensaje",
        lambda chat_id, texto, **kwargs: (enviados.append((str(chat_id), texto)), {"message_id": len(enviados)})[1],
    )

    update_1 = {"update_id": 9001, "message": {"chat": {"id": 778899}, "text": "/start"}}
    r_malo = cliente.post(
        "/api/conversacion/telegram/webhook",
        json=update_1,
        headers={"X-Telegram-Bot-Api-Secret-Token": "invalido"},
    )
    assert r_malo.status_code == 403

    r_ok_1 = cliente.post(
        "/api/conversacion/telegram/webhook",
        json=update_1,
        headers={"X-Telegram-Bot-Api-Secret-Token": cfg.webhook_secret},
    )
    assert r_ok_1.status_code == 200
    assert r_ok_1.headers["cache-control"] == "no-store"
    assert r_ok_1.json()["procesado"] is True
    assert len(enviados) == 1
    assert enviados[0][0] == "778899"

    # Reintento duplicado con el mismo update_id: no vuelve a procesar ni reenvía mensaje.
    r_dup = cliente.post(
        "/api/conversacion/telegram/webhook",
        json=update_1,
        headers={"X-Telegram-Bot-Api-Secret-Token": cfg.webhook_secret},
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["procesado"] is False
    assert r_dup.json()["motivo"] == "duplicado"
    assert len(enviados) == 1

    # Segundo turno en el mismo chat.
    update_2 = {"update_id": 9002, "message": {"chat": {"id": 778899}, "text": "Ana Ficticia"}}
    r_ok_2 = cliente.post(
        "/api/conversacion/telegram/webhook",
        json=update_2,
        headers={"X-Telegram-Bot-Api-Secret-Token": cfg.webhook_secret},
    )
    assert r_ok_2.status_code == 200
    assert r_ok_2.json()["procesado"] is True
    assert len(enviados) == 2
