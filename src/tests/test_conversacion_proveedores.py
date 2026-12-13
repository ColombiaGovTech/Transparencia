"""Pruebas de adaptadores reales de conversación (#23, #97): Azure AI Speech, Anthropic, Telegram y WhatsApp.

Usan un transporte inyectado en memoria (sin llamadas de red reales) para validar:
- URL de región (`eastus2`) e idioma (`es-CO`) en Azure AI Speech (ADR 0005).
- Extracción JSON estructurada y reporte de `inference_geo` en Anthropic (ADR 0011).
- Apagado automático si falta llave o es llave de ejemplo (ADR 0003).
- Selección de canal de mensajería por configuración (`conversacion.canal_mensajeria`)
  manteniendo WhatsApp apagado por defecto y reactivable sin tocar código (ADR 0004, ADR 0014).
- Contrato común de ambos adaptadores (`AdaptadorTelegram` y `AdaptadorWhatsApp`) sobre el
  mismo motor conversacional: verificación de webhook, extracción normalizada, turnos e idempotencia.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modulos.conversacion import (
    canal_mensajeria,
    capacidades,
    configuracion,
    kapso,
    proveedores,
    rutas,
    telegram,
    whatsapp,
)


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


def test_extractor_anthropic_responde_libre_para_don_dato_con_la_misma_llave():
    captura: dict[str, Any] = {}

    def transporte(url: str, cuerpo: bytes, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        captura.update({"url": url, "cuerpo": json.loads(cuerpo.decode("utf-8")), "cabeceras": cabeceras})
        return 200, json.dumps({"content": [{"type": "text", "text": "Puede corregir su dirección en Mi registro."}]}).encode("utf-8")

    ext = proveedores.ExtractorAnthropic(llave="sk-ant-ficticia", modelo="claude-sonnet-4-6", transporte=transporte)
    respuesta = ext.responder("¿Puedo cambiar mi dirección?", "Pantalla: Mi registro. Rol: comerciante.")

    assert respuesta == "Puede corregir su dirección en Mi registro."
    assert captura["url"] == "https://api.anthropic.com/v1/messages"
    assert captura["cabeceras"]["x-api-key"] == "sk-ant-ficticia"
    assert captura["cuerpo"]["model"] == "claude-sonnet-4-6"
    assert "Don Dato" in captura["cuerpo"]["system"]
    assert "No pidas documento, celular ni clave" in captura["cuerpo"]["system"]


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


def test_seleccion_canal_mensajeria(monkeypatch: pytest.MonkeyPatch):
    rutas._SESIONES_MENSAJERIA.clear()
    rutas._EVENTOS_MENSAJERIA_VISTOS.clear()
    cliente = TestClient(app)

    # Con canal_mensajeria=telegram (vigente), WhatsApp responde 503 incluso si tuviera credenciales.
    monkeypatch.setattr(canal_mensajeria, "canal_activo", lambda: "telegram")
    monkeypatch.setattr(canal_mensajeria, "canales_activos", lambda: frozenset({"telegram"}))
    monkeypatch.setattr(
        whatsapp,
        "configuracion_whatsapp",
        lambda: {"verify_token": "verify-ok", "app_secret": "secreto-wa-ok"},
    )
    assert cliente.get("/api/conversacion/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify-ok", "hub.challenge": "abc"}).status_code == 503
    assert cliente.post("/api/conversacion/whatsapp/webhook", json={"entry": []}).status_code == 503

    # Al cambiar canal_mensajeria=whatsapp en configuración (sin tocar código), WhatsApp se activa y Telegram se apaga.
    monkeypatch.setattr(canal_mensajeria, "canal_activo", lambda: "whatsapp")
    monkeypatch.setattr(canal_mensajeria, "canales_activos", lambda: frozenset({"whatsapp"}))
    monkeypatch.setattr(
        telegram,
        "configuracion_telegram",
        lambda: telegram.ConfiguracionTelegram(bot_token="123456:token-ok", webhook_secret="sec-ok"),
    )
    assert cliente.post("/api/conversacion/telegram/webhook", json={"update_id": 1}).status_code == 503

    r_verify = cliente.get(
        "/api/conversacion/whatsapp/webhook",
        params={"hub.mode": "subscribe", "hub.verify_token": "verify-ok", "hub.challenge": "reto-42"},
    )
    assert r_verify.status_code == 200
    assert r_verify.text == "reto-42"


def test_telegram_y_whatsapp_por_kapso_pueden_estar_activos_a_la_vez(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TRAZA_CANAL_MENSAJERIA", "telegram,whatsapp")
    assert canal_mensajeria.canales_activos() == frozenset({"telegram", "whatsapp"})
    assert canal_mensajeria.canal_habilitado("telegram") is True
    assert canal_mensajeria.canal_habilitado("whatsapp") is True
    assert canal_mensajeria.canal_habilitado("kapso") is True  # alias técnico
    assert canal_mensajeria.canal_activo() == "telegram"

    monkeypatch.setattr(
        telegram,
        "configuracion_telegram",
        lambda: telegram.ConfiguracionTelegram(bot_token="123456:token-ok", webhook_secret="sec-ok"),
    )
    monkeypatch.setattr(
        kapso,
        "configuracion_kapso",
        lambda: kapso.ConfiguracionKapso(api_key="llave-ok", phone_number_id="1", webhook_secret="secreto-ok"),
    )
    assert telegram.AdaptadorTelegram().activo_para_webhook() is True
    assert kapso.AdaptadorKapso().activo_para_webhook() is True


@pytest.mark.parametrize("canal", ["telegram", "whatsapp"])
def test_contrato_adaptadores_mensajeria(
    canal: str, monkeypatch: pytest.MonkeyPatch
):
    """Telegram y WhatsApp implementan AdaptadorMensajeria y producen el mismo flujo en el motor (#97)."""
    rutas._SESIONES_MENSAJERIA.clear()
    rutas._EVENTOS_MENSAJERIA_VISTOS.clear()
    monkeypatch.setattr(canal_mensajeria, "canal_activo", lambda: canal)
    monkeypatch.setattr(canal_mensajeria, "canales_activos", lambda: frozenset({canal}))
    enviados: list[tuple[str, str]] = []

    if canal == "telegram":
        cfg_tg = telegram.ConfiguracionTelegram(bot_token="123456:token-contrato", webhook_secret="sec-contrato")
        adaptador: canal_mensajeria.AdaptadorMensajeria = telegram.AdaptadorTelegram(config=cfg_tg)
        monkeypatch.setattr(
            telegram,
            "enviar_mensaje",
            lambda chat_id, texto, **kwargs: (enviados.append((str(chat_id), texto)), {"message_id": len(enviados)})[1],
        )
        payload_1: dict[str, Any] = {"update_id": 5001, "message": {"chat": {"id": 445566}, "text": "/start"}}
        payload_2: dict[str, Any] = {"update_id": 5002, "message": {"chat": {"id": 445566}, "text": "Ana Ficticia"}}
        cuerpo_1 = json.dumps(payload_1).encode("utf-8")
        cabeceras_ok = {"X-Telegram-Bot-Api-Secret-Token": cfg_tg.webhook_secret}
        cabeceras_mal = {"X-Telegram-Bot-Api-Secret-Token": "invalido"}
        id_1, id_2 = "5001", "5002"
    else:
        secreto_wa = "secreto-wa-contrato"
        adaptador = whatsapp.AdaptadorWhatsApp(config={"verify_token": "vt-ok", "app_secret": secreto_wa})

        def _evento_wa(mid: str, texto: str) -> dict[str, Any]:
            return {
                "entry": [
                    {
                        "changes": [
                            {
                                "value": {
                                    "messages": [
                                        {"id": mid, "from": "573990000044", "type": "text", "text": {"body": texto}}
                                    ]
                                }
                            }
                        ]
                    }
                ]
            }

        payload_1 = _evento_wa("wamid.5001", "Hola")
        payload_2 = _evento_wa("wamid.5002", "Ana Ficticia")
        cuerpo_1 = json.dumps(payload_1).encode("utf-8")
        firma_1 = "sha256=" + hmac.new(secreto_wa.encode("utf-8"), cuerpo_1, hashlib.sha256).hexdigest()
        cabeceras_ok = {"X-Hub-Signature-256": firma_1}
        cabeceras_mal = {"X-Hub-Signature-256": "sha256=0000"}
        id_1, id_2 = "wamid.5001", "wamid.5002"

    assert isinstance(adaptador, canal_mensajeria.AdaptadorMensajeria)
    assert adaptador.canal == canal
    assert adaptador.activo_para_webhook() is True
    assert adaptador.verificar_webhook(cuerpo_1, cabeceras_ok) is True
    assert adaptador.verificar_webhook(cuerpo_1, cabeceras_mal) is False
    assert adaptador.verificar_webhook(cuerpo_1, {}) is False

    entrantes_1 = adaptador.extraer_entrantes(payload_1)
    assert len(entrantes_1) == 1
    assert entrantes_1[0].canal == canal
    assert entrantes_1[0].id_evento == id_1

    # Turno 1: abre conversación sobre el motor y genera respuesta de TRAZA.
    res_1 = rutas.procesar_evento_de_adaptador(adaptador, payload_1, enviar=True)
    assert len(res_1) == 1
    assert res_1[0]["procesado"] is True
    assert res_1[0]["canal"] == canal
    assert res_1[0]["id_evento"] == id_1
    assert res_1[0]["respuesta"]

    # Reintento duplicado con el mismo id_evento: no reprocesa.
    res_dup = rutas.procesar_evento_de_adaptador(adaptador, payload_1, enviar=True)
    assert res_dup == [{"procesado": False, "motivo": "duplicado", "id_evento": id_1, "canal": canal}]

    # Turno 2: avanza la misma conversación en el motor.
    res_2 = rutas.procesar_evento_de_adaptador(adaptador, payload_2, enviar=True)
    assert len(res_2) == 1
    assert res_2[0]["procesado"] is True
    assert res_2[0]["id_evento"] == id_2
    assert res_2[0]["respuesta"]

    if canal == "telegram":
        assert len(enviados) == 2


def test_webhook_telegram_http_503_403_200_e_idempotencia(monkeypatch: pytest.MonkeyPatch):
    rutas._SESIONES_MENSAJERIA.clear()
    rutas._EVENTOS_MENSAJERIA_VISTOS.clear()
    monkeypatch.setattr(canal_mensajeria, "canal_activo", lambda: "telegram")
    monkeypatch.setattr(canal_mensajeria, "canales_activos", lambda: frozenset({"telegram"}))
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

    r_dup = cliente.post(
        "/api/conversacion/telegram/webhook",
        json=update_1,
        headers={"X-Telegram-Bot-Api-Secret-Token": cfg.webhook_secret},
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["procesado"] is False
    assert r_dup.json()["motivo"] == "duplicado"
    assert len(enviados) == 1

    update_2 = {"update_id": 9002, "message": {"chat": {"id": 778899}, "text": "Ana Ficticia"}}
    r_ok_2 = cliente.post(
        "/api/conversacion/telegram/webhook",
        json=update_2,
        headers={"X-Telegram-Bot-Api-Secret-Token": cfg.webhook_secret},
    )
    assert r_ok_2.status_code == 200
    assert r_ok_2.json()["procesado"] is True
    assert len(enviados) == 2
