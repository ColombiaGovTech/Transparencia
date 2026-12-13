"""Telegram no debe cerrar el registro sin la cédula (#108)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modulos.conversacion import canal_mensajeria, rutas, telegram


def test_telegram_pide_el_documento_y_lo_recibe_en_un_solo_mensaje(monkeypatch: pytest.MonkeyPatch):
    """En Telegram no hay campo aparte: el motor pregunta tipo y número y acepta "CC 987654321"."""
    rutas._SESIONES_MENSAJERIA.clear()
    rutas._EVENTOS_MENSAJERIA_VISTOS.clear()
    monkeypatch.setattr(canal_mensajeria, "canal_activo", lambda: "telegram")
    cfg = telegram.ConfiguracionTelegram(bot_token="123456:token-documento", webhook_secret="secreto-documento")
    monkeypatch.setattr(telegram, "configuracion_telegram", lambda: cfg)
    monkeypatch.setattr(telegram, "enviar_mensaje", lambda chat_id, texto, **kwargs: {"message_id": 1})
    cliente = TestClient(app)

    def enviar(indice: int, texto: str) -> str:
        r = cliente.post(
            "/api/conversacion/telegram/webhook",
            json={"update_id": indice, "message": {"chat": {"id": 998877}, "text": texto}},
            headers={"X-Telegram-Bot-Api-Secret-Token": cfg.webhook_secret},
        )
        assert r.status_code == 200, r.text
        return str(r.json().get("respuesta") or "")

    enviar(11001, "/start")
    for indice, texto in enumerate(
        ["Ana Ficticia", "Panadería La Niña", "Cali", "San Pedro (Centro)", "Calle 1 # 2-3",
         "local destruido", "3123456789"],
        start=11002,
    ):
        enviar(indice, texto)
    pregunta = enviar(11009, "987654321")
    assert "tipo de documento" in pregunta.lower()
    resumen = enviar(11010, "CC 987654321")
    assert "Tipo de documento: CC" in resumen
    assert "Número de documento: terminado en 321" in resumen
    assert "resumen" in resumen.lower()
    enviar(11011, "sí")
    cierre = enviar(11012, "sí")
    assert "registro" in cierre.lower()
    assert "número de solicitud" in cierre.lower()
    assert "código QR es" in cierre


def test_barrio_acepta_el_nombre_sin_parentesis_y_el_alias():
    from app.modulos.conversacion import interpretar
    from app.modulos.registro import catalogos

    barrios = [{"codigo": b.codigo, "nombre": b.nombre} for b in catalogos.BARRIOS_POR_CIUDAD["Cali"]]
    assert interpretar.barrio("San Pedro", barrios) == "cali-san-pedro"
    assert interpretar.barrio("San Pedro (Centro)", barrios) == "cali-san-pedro"
    assert interpretar.barrio("Cali, San Pedro", barrios) == "cali-san-pedro"
    assert interpretar.barrio("Centro", barrios) == "cali-san-pedro"
    assert interpretar.barrio("San", barrios) is None, "un prefijo ambiguo se vuelve a preguntar"


def test_documento_acepta_tipo_y_numero_juntos_y_sin_espacio():
    from app.modulos.conversacion import interpretar
    from app.modulos.registro import catalogos

    tipos = [{"codigo": c, "etiqueta": n} for c, n in catalogos.TIPOS_DOCUMENTO]
    assert interpretar.documento("CC987654321", tipos) == ("CC", "987654321")
    assert interpretar.documento("cédula 98.765.432", tipos) == ("CC", "98765432")
    assert interpretar.documento("PPT 123456", tipos) == ("PPT", "123456")
