"""Administración del webhook de Telegram contra la API desplegada (ADR 0014)."""

from __future__ import annotations

import json

import pytest

from app.modulos.conversacion import telegram


def _transporte(estado: int = 200, respuesta: bytes = b'{"ok": true, "result": true}'):
    llamadas: list[tuple[str, bytes | None, dict[str, str], float]] = []

    def enviar(url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float):
        llamadas.append((url, cuerpo, cabeceras, timeout))
        return estado, respuesta

    return llamadas, enviar


def test_url_webhook_acepta_raiz_ruta_y_url_completa():
    assert telegram.url_webhook("https://api.arkoiot.com") == "https://api.arkoiot.com/api/conversacion/telegram/webhook"
    assert telegram.url_webhook("https://api.arkoiot.com/") == "https://api.arkoiot.com/api/conversacion/telegram/webhook"
    completa = "https://api.arkoiot.com/api/conversacion/telegram/webhook"
    assert telegram.url_webhook(completa) == completa
    assert telegram.url_webhook("http://api.arkoiot.com") == ""
    assert telegram.url_webhook("") == ""


def test_registrar_webhook_envia_la_url_el_secreto_y_no_devuelve_el_token():
    cfg = telegram.ConfiguracionTelegram(bot_token="123456:token-ficticio", webhook_secret="secreto_de_prueba-01")
    llamadas, transporte = _transporte()

    resultado = telegram.registrar_webhook("https://api.arkoiot.com", config=cfg, transporte=transporte)

    assert resultado == {"url": "https://api.arkoiot.com/api/conversacion/telegram/webhook", "registrado": True}
    assert "token-ficticio" not in json.dumps(resultado)
    url, cuerpo, _, _ = llamadas[0]
    assert url == "https://api.telegram.org/bot123456:token-ficticio/setWebhook"
    enviado = json.loads((cuerpo or b"{}").decode("utf-8"))
    assert enviado["url"] == resultado["url"]
    assert enviado["secret_token"] == "secreto_de_prueba-01"
    assert enviado["allowed_updates"] == ["message"]


def test_registrar_webhook_exige_https_y_secreto_valido():
    cfg = telegram.ConfiguracionTelegram(bot_token="123456:token-ficticio", webhook_secret="secreto-01")
    with pytest.raises(telegram.ErrorTelegram):
        telegram.registrar_webhook("http://api.arkoiot.com", config=cfg, transporte=_transporte()[1])

    sin_secreto = telegram.ConfiguracionTelegram(bot_token="123456:token-ficticio", webhook_secret="")
    with pytest.raises(telegram.TelegramNoConfigurado):
        telegram.registrar_webhook("https://api.arkoiot.com", config=sin_secreto, transporte=_transporte()[1])

    invalido = telegram.ConfiguracionTelegram(bot_token="123456:token-ficticio", webhook_secret="no vale con espacios")
    with pytest.raises(telegram.ErrorTelegram):
        telegram.registrar_webhook("https://api.arkoiot.com", config=invalido, transporte=_transporte()[1])


def test_informacion_webhook_resume_sin_exponer_el_token():
    cfg = telegram.ConfiguracionTelegram(bot_token="123456:token-ficticio", webhook_secret="secreto-01")
    _, transporte = _transporte(
        respuesta=(
            b'{"ok": true, "result": {"url": "https://api.arkoiot.com/api/conversacion/telegram/webhook",'
            b' "pending_update_count": 2, "last_error_message": "failure"}}'
        )
    )

    info = telegram.informacion_webhook(config=cfg, transporte=transporte)

    assert info["url"].endswith("/api/conversacion/telegram/webhook")
    assert info["pendientes"] == 2
    assert info["ultimo_error"] == "failure"
