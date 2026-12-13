"""Pruebas del canal WhatsApp por Kapso (ADR 0023).

Transporte inyectado en memoria: ninguna prueba llama a Kapso. Datos ficticios.
- Firma `X-Webhook-Signature` (HMAC-SHA256 hexadecimal) en tiempo constante.
- Extracción de `whatsapp.message.received` suelto y en lote; eventos de estado ignorados.
- Envío de texto por `to` (teléfono) o `recipient` (BSUID) y error sin datos personales.
- Audio solo en memoria con verificación de tamaño y huella.
- Selección del canal por `TRAZA_CANAL_MENSAJERIA` y webhook HTTP 503, 403, 400, 200 e idempotencia.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.modulos.conversacion import canal_mensajeria, kapso, rutas

SECRETO = "secreto-kapso-ok"
CFG = kapso.ConfiguracionKapso(api_key="llave-ficticia", phone_number_id="1000000000", webhook_secret=SECRETO)
TELEFONO = "573000000001"  # ficticio


def _firma(cuerpo: bytes, secreto: str = SECRETO) -> str:
    return hmac.new(secreto.encode("utf-8"), cuerpo, hashlib.sha256).hexdigest()


def _evento_texto(mid: str, texto: str, telefono: str = TELEFONO) -> dict[str, Any]:
    return {
        "message": {
            "id": mid,
            "timestamp": "1730092800",
            "type": "text",
            "from": telefono,
            "text": {"body": texto},
            "kapso": {"direction": "inbound", "status": "received"},
        },
        "conversation": {"id": "conv_ficticia", "phone_number": telefono, "phone_number_id": "1000000000"},
        "is_new_conversation": False,
        "phone_number_id": "1000000000",
    }


def test_firma_valida_invalida_y_sin_secreto():
    cuerpo = b'{"hola": "mundo"}'
    assert kapso.verificar_firma(cuerpo, _firma(cuerpo), SECRETO) is True
    assert kapso.verificar_firma(cuerpo, "sha256=" + _firma(cuerpo), SECRETO) is True
    assert kapso.verificar_firma(cuerpo, _firma(cuerpo).upper(), SECRETO) is True
    assert kapso.verificar_firma(cuerpo + b" ", _firma(cuerpo), SECRETO) is False
    assert kapso.verificar_firma(cuerpo, _firma(cuerpo, "otro-secreto"), SECRETO) is False
    assert kapso.verificar_firma(cuerpo, None, SECRETO) is False
    assert kapso.verificar_firma(cuerpo, _firma(cuerpo, ""), "") is False


def test_extrae_texto_audio_y_lote_e_ignora_estados():
    suelto = _evento_texto("wamid.1", "Hola TRAZA")
    msgs = kapso.extraer_mensajes(suelto, "whatsapp.message.received")
    assert [(m.message_id, m.remitente, m.texto) for m in msgs] == [("wamid.1", TELEFONO, "Hola TRAZA")]

    assert kapso.extraer_mensajes(suelto, "whatsapp.message.delivered") == []

    audio = {
        "message": {"id": "wamid.2", "type": "audio", "from": TELEFONO, "audio": {"id": "media_9", "mime_type": "audio/ogg; codecs=opus"}},
        "conversation": {"id": "conv_ficticia"},
    }
    lote = {
        "type": "whatsapp.message.received",
        "batch": True,
        "data": [suelto, audio, _evento_texto("wamid.3", "Segundo")],
        "batch_info": {"size": 3},
    }
    msgs = kapso.extraer_mensajes(lote)
    assert [m.message_id for m in msgs] == ["wamid.1", "wamid.2", "wamid.3"]
    assert msgs[1].audio_id == "media_9" and msgs[1].audio_mime.startswith("audio/ogg")

    saliente = _evento_texto("wamid.4", "eco")
    saliente["message"]["kapso"]["direction"] = "outbound"
    assert kapso.extraer_mensajes(saliente) == []

    sin_telefono = _evento_texto("wamid.5", "Hola")
    del sin_telefono["message"]["from"]
    sin_telefono["conversation"] = {"business_scoped_user_id": "CO.123456789"}
    assert kapso.extraer_mensajes(sin_telefono)[0].remitente == "CO.123456789"


def test_enviar_texto_por_telefono_y_por_bsuid():
    capturas: list[dict[str, Any]] = []

    def transporte(url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        capturas.append({"url": url, "cuerpo": json.loads(cuerpo or b"{}"), "cabeceras": cabeceras})
        return 200, b'{"messaging_product":"whatsapp","messages":[{"id":"wamid.salida"}]}'

    assert kapso.enviar_texto("+" + TELEFONO, "Hola", config=CFG, transporte=transporte) == "wamid.salida"
    assert capturas[0]["url"] == "https://api.kapso.ai/meta/whatsapp/v24.0/1000000000/messages"
    assert capturas[0]["cabeceras"]["X-API-Key"] == "llave-ficticia"
    assert capturas[0]["cuerpo"]["to"] == TELEFONO
    assert capturas[0]["cuerpo"]["text"]["body"] == "Hola"

    kapso.enviar_texto("CO.123456789", "x" * 5000, config=CFG, transporte=transporte)
    assert capturas[1]["cuerpo"]["recipient"] == "CO.123456789"
    assert "to" not in capturas[1]["cuerpo"]
    assert len(capturas[1]["cuerpo"]["text"]["body"]) == kapso.LIMITE_TEXTO_WHATSAPP


def test_error_de_envio_no_expone_llave_ni_telefono():
    def transporte(url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        return 400, json.dumps({"error": {"code": 131047, "message": f"Re-engagement {TELEFONO}"}}).encode()

    with pytest.raises(kapso.ErrorKapso) as exc:
        kapso.enviar_texto(TELEFONO, "Hola", config=CFG, transporte=transporte)
    assert "131047" in str(exc.value)
    assert TELEFONO not in str(exc.value) and "llave-ficticia" not in str(exc.value)

    def transporte_kapso(url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        # Forma real observada el 2026-12-13 al enviar a un número sin ventana abierta.
        return 422, b'{"error":"Cannot send non-template messages outside the 24-hour window.","next_steps":"Send a template"}'

    with pytest.raises(kapso.ErrorKapso, match="ventana de 24 horas"):
        kapso.enviar_texto(TELEFONO, "Hola", config=CFG, transporte=transporte_kapso)

    with pytest.raises(kapso.KapsoNoConfigurado):
        kapso.enviar_texto(TELEFONO, "Hola", config=kapso.ConfiguracionKapso(), transporte=transporte)


def test_audio_en_memoria_verifica_tamano_y_huella():
    contenido = b"OggS" + b"\x01" * 60

    def transporte_para(declarado: int, sha: str):
        def transporte(url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
            if url.startswith("https://api.kapso.ai/meta/whatsapp/v24.0/media_9"):
                assert "phone_number_id=1000000000" in url
                return 200, json.dumps(
                    {
                        "id": "media_9",
                        "file_size": str(declarado),
                        "sha256": sha,
                        "download_url": "https://api.kapso.ai/meta/whatsapp/media_download?token=t",
                    }
                ).encode()
            assert url.startswith("https://api.kapso.ai/meta/whatsapp/media_download")
            assert "X-API-Key" not in cabeceras
            return 200, contenido

        return transporte

    huella = hashlib.sha256(contenido).hexdigest()
    assert kapso.descargar_audio_en_memoria("media_9", config=CFG, transporte=transporte_para(len(contenido), huella)) == contenido
    with pytest.raises(kapso.ErrorKapso, match="tamaño"):
        kapso.descargar_audio_en_memoria("media_9", config=CFG, transporte=transporte_para(len(contenido) + 1, huella))
    with pytest.raises(kapso.ErrorKapso, match="huella"):
        kapso.descargar_audio_en_memoria("media_9", config=CFG, transporte=transporte_para(len(contenido), "0" * 64))
    with pytest.raises(kapso.ErrorKapso, match="máximo"):
        kapso.descargar_audio_en_memoria("media_9", config=CFG, transporte=transporte_para(10**9, huella))


def test_canal_por_variable_de_entorno(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KAPSO_API_KEY", "llave-env")
    monkeypatch.setenv("KAPSO_PHONE_NUMBER_ID", "2000000000")
    monkeypatch.setenv("TRAZA_CANAL_MENSAJERIA", "kapso")
    assert canal_mensajeria.canal_activo() == "whatsapp"
    assert isinstance(canal_mensajeria.adaptador_activo(), kapso.AdaptadorKapso)
    monkeypatch.setenv("TRAZA_CANAL_MENSAJERIA", "ninguno")
    assert canal_mensajeria.adaptador_activo() is None
    monkeypatch.setenv("TRAZA_CANAL_MENSAJERIA", "desconocido")
    assert canal_mensajeria.canal_activo() == "ninguno"


def test_configuracion_toma_variables_kapso(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("KAPSO_API_KEY", "llave-env")
    monkeypatch.setenv("KAPSO_PHONE_NUMBER_ID", "2000000000")
    monkeypatch.setenv("KAPSO_WEBHOOK_SECRET", "secreto-env")
    cfg = kapso.configuracion_kapso()
    assert (cfg.api_key, cfg.phone_number_id, cfg.webhook_secret) == ("llave-env", "2000000000", "secreto-env")
    assert cfg.webhook_activo


def test_webhook_kapso_http_e_idempotencia(monkeypatch: pytest.MonkeyPatch):
    rutas._SESIONES_MENSAJERIA.clear()
    rutas._EVENTOS_MENSAJERIA_VISTOS.clear()
    cliente = TestClient(app)
    ruta = "/api/conversacion/kapso/webhook"

    # Con otro canal activo, Kapso queda apagado aunque tenga credenciales.
    monkeypatch.setattr(kapso, "configuracion_kapso", lambda: CFG)
    monkeypatch.setenv("TRAZA_CANAL_MENSAJERIA", "telegram")
    assert cliente.post(ruta, json={}).status_code == 503

    monkeypatch.setenv("TRAZA_CANAL_MENSAJERIA", "kapso")
    enviados: list[tuple[str, str]] = []
    monkeypatch.setattr(kapso, "enviar_texto", lambda destino, texto, **kw: (enviados.append((destino, texto)), "wamid.x")[1])

    def post(payload: dict[str, Any], *, firma: str | None = None, evento: str = "whatsapp.message.received"):
        cuerpo = json.dumps(payload).encode("utf-8")
        cabeceras = {
            "Content-Type": "application/json",
            "X-Webhook-Event": evento,
            "X-Webhook-Signature": firma if firma is not None else _firma(cuerpo),
        }
        return cliente.post(ruta, content=cuerpo, headers=cabeceras)

    primero = _evento_texto("wamid.k1", "Hola")
    assert post(primero, firma="0" * 64).status_code == 403
    assert enviados == []

    r1 = post(primero)
    assert r1.status_code == 200
    assert r1.headers["cache-control"] == "no-store"
    assert r1.json() == {"recibidos": 1}
    assert len(enviados) == 1 and enviados[0][0] == TELEFONO and enviados[0][1]

    # Reintento de Kapso con el mismo mensaje: no se responde dos veces.
    assert post(primero).status_code == 200
    assert len(enviados) == 1

    # Segundo turno llega en lote y avanza la misma conversación.
    lote = {"type": "whatsapp.message.received", "batch": True, "data": [_evento_texto("wamid.k2", "Ana Ficticia")]}
    assert post(lote).status_code == 200
    assert len(enviados) == 2

    # Eventos de estado se aceptan sin responder.
    estado = post(_evento_texto("wamid.k2", "Ana Ficticia"), evento="whatsapp.message.delivered")
    assert estado.status_code == 200 and estado.json() == {"recibidos": 0}
    assert len(enviados) == 2

    cuerpo_malo = b"no es json"
    malo = cliente.post(ruta, content=cuerpo_malo, headers={"X-Webhook-Signature": _firma(cuerpo_malo)})
    assert malo.status_code == 400


def test_phone_number_id_numerico_del_cd(monkeypatch: pytest.MonkeyPatch):
    """El CD convierte en número JSON los secrets de solo dígitos; el canal no debe apagarse por eso."""
    from app.nucleo import configuracion as nucleo

    bloque = {"api_key": "llave-ficticia", "phone_number_id": 1000000000, "webhook_secret": SECRETO}
    monkeypatch.delenv("KAPSO_PHONE_NUMBER_ID", raising=False)
    monkeypatch.setattr(nucleo, "seccion", lambda nombre: {"kapso": bloque} if nombre == "conversacion" else {})
    cfg = kapso.configuracion_kapso()
    assert cfg.phone_number_id == "1000000000"
    assert cfg.webhook_activo


def test_firma_no_ascii_es_invalida_no_error():
    assert kapso.verificar_firma(b"{}", "ééé", SECRETO) is False


def test_audio_sin_url_firmada_de_kapso_no_envia_la_llave():
    llamadas: list[str] = []

    def transporte(url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        llamadas.append(url)
        return 200, json.dumps({"id": "media_9", "url": "https://otro-host.example/archivo"}).encode()

    with pytest.raises(kapso.ErrorKapso, match="URL de descarga"):
        kapso.descargar_audio_en_memoria("media_9", config=CFG, transporte=transporte)
    assert len(llamadas) == 1


def test_lote_un_fallo_no_deja_sin_respuesta_a_los_demas(monkeypatch: pytest.MonkeyPatch):
    rutas._SESIONES_MENSAJERIA.clear()
    rutas._EVENTOS_MENSAJERIA_VISTOS.clear()
    monkeypatch.setattr(kapso, "configuracion_kapso", lambda: CFG)
    monkeypatch.setenv("TRAZA_CANAL_MENSAJERIA", "kapso")
    enviados: list[str] = []

    def enviar(destino: str, texto: str, **kw: Any) -> str:
        if destino == "573000000009":
            raise kapso.ErrorKapso("Kapso respondió HTTP 422 (fuera de la ventana de 24 horas).")
        enviados.append(destino)
        return "wamid.x"

    monkeypatch.setattr(kapso, "enviar_texto", enviar)
    lote = {
        "type": "whatsapp.message.received",
        "batch": True,
        "data": [_evento_texto("wamid.l1", "Hola", "573000000009"), _evento_texto("wamid.l2", "Hola", TELEFONO)],
    }
    cuerpo = json.dumps(lote).encode("utf-8")
    r = TestClient(app).post(
        "/api/conversacion/kapso/webhook",
        content=cuerpo,
        headers={"X-Webhook-Signature": _firma(cuerpo), "X-Webhook-Batch": "true"},
    )
    assert r.status_code == 200 and r.json() == {"recibidos": 2}
    assert enviados == [TELEFONO]


# ------------------------------------------------------------------ Don Dato por WhatsApp

class _Canal:
    """Doble de AdaptadorKapso que guarda lo enviado en memoria."""

    def __init__(self, audios_entrantes: dict[str, bytes] | None = None) -> None:
        self.real = kapso.AdaptadorKapso(config=CFG)
        self.canal = self.real.canal
        self.textos: list[str] = []
        self.audios: list[bytes] = []
        self._entrantes = audios_entrantes or {}

    def secreto_sesion(self) -> str:
        return self.real.secreto_sesion()

    def extraer_entrantes(self, payload: dict[str, Any]) -> list[Any]:
        return self.real.extraer_entrantes(payload)

    def descargar_audio(self, audio_id: str) -> bytes:
        return self._entrantes[audio_id]

    def enviar_respuesta(self, remitente: str, texto: str) -> bool:
        self.textos.append(texto)
        return True

    def enviar_audio(self, remitente: str, audio: bytes, tipo_mime: str = "audio/mpeg") -> bool:
        self.audios.append(audio)
        return True


@pytest.fixture
def limpio():
    from app.modulos.conversacion import capacidades

    rutas._SESIONES_MENSAJERIA.clear()
    rutas._EVENTOS_MENSAJERIA_VISTOS.clear()
    rutas._MODO_KAPSO.clear()
    rutas._VISTOS_ASISTENTE.clear()
    rutas._AVISADOS.clear()
    rutas.TOPE_WHATSAPP.reiniciar()
    rutas.TOPE_VOZ_WHATSAPP.reiniciar()
    capacidades.fijar()
    yield capacidades
    capacidades.fijar()


def test_whatsapp_saluda_responde_con_la_pagina_y_pasa_al_registro(limpio):
    canal = _Canal()
    rutas.atender_kapso(canal, _evento_texto("wamid.d1", "Hola"))
    assert "Don Dato" in canal.textos[-1] and "REGISTRARME" in canal.textos[-1]

    rutas.atender_kapso(canal, _evento_texto("wamid.d1", "Hola"))  # reintento: no repite
    assert len(canal.textos) == 1

    rutas.atender_kapso(canal, _evento_texto("wamid.d2", "¿Qué ofertas de apoyo hay?"))
    assert len(canal.textos) == 2 and "REGISTRARME" in canal.textos[-1]
    assert canal.audios == []  # preguntó por escrito: se responde por escrito

    rutas.atender_kapso(canal, _evento_texto("wamid.d3", "Quiero registrarme"))
    assert rutas.PIE_REGISTRO in canal.textos[-1]
    assert list(rutas._MODO_KAPSO.values()) == ["registro"]

    rutas.atender_kapso(canal, _evento_texto("wamid.d4", "Ana Ficticia"))
    assert rutas.PIE_REGISTRO in canal.textos[-1]

    rutas.atender_kapso(canal, _evento_texto("wamid.d5", "Salir"))
    assert canal.textos[-1].startswith(rutas.SALIO_DEL_REGISTRO)
    assert rutas._MODO_KAPSO == {}


def _nota(mid: str, media: str) -> dict[str, Any]:
    return {
        "message": {"id": mid, "type": "audio", "from": TELEFONO, "audio": {"id": media, "mime_type": "audio/ogg; codecs=opus"}},
        "conversation": {"id": "conv_ficticia"},
    }


def test_whatsapp_nota_de_voz_se_responde_de_una_vez_en_voz(limpio):
    audio = b"OggS" + b"\x02" * 80
    limpio.fijar(
        transcriptor=limpio.TranscriptorDePrueba(textos={audio: "qué ofertas de apoyo hay"}),
        sintetizador=limpio.SintetizadorDePrueba(),
    )
    canal = _Canal({"media_1": audio})
    rutas.atender_kapso(canal, _nota("wamid.v1", "media_1"))
    assert len(canal.textos) == 1 and canal.textos[0].startswith(rutas.ACEPTACION_WHATSAPP)
    assert "REGISTRARME" in canal.textos[0] and "Microsoft" not in canal.textos[0]
    assert len(canal.audios) == 1 and canal.audios[0]


def test_whatsapp_linea_de_aceptacion_solo_la_primera_vez(limpio):
    canal = _Canal()
    rutas.atender_kapso(canal, _evento_texto("wamid.a1", "Hola"))
    rutas.atender_kapso(canal, _evento_texto("wamid.a2", "¿Qué hacen con mis datos?"))
    assert canal.textos[0].startswith(rutas.ACEPTACION_WHATSAPP)
    assert rutas.ACEPTACION_WHATSAPP not in canal.textos[1]


def test_whatsapp_registro_con_asistentes_no_muestra_el_aviso_largo(limpio):
    class Extractor:
        proveedor = "Proveedor de prueba"

        def extraer(self, texto: str, catalogo: Any) -> Any:
            return limpio.Extraccion(campos={}, inference_geo="us")

    limpio.fijar(extractor=Extractor())
    canal = _Canal()
    rutas.atender_kapso(canal, _evento_texto("wamid.r1", "REGISTRARME"))
    texto = canal.textos[-1]
    assert "Proveedor de prueba" not in texto and "«sí» o «no»" not in texto
    assert "Cuéntenos con sus palabras" in texto and rutas.PIE_REGISTRO in texto
    assert texto.startswith(rutas.ACEPTACION_WHATSAPP)


def test_whatsapp_respuesta_libre_no_va_a_la_voz(limpio):
    audio = b"OggS" + b"\x03" * 80
    hablado: list[str] = []

    class Sintetizador:
        proveedor = "doble"

        def sintetizar(self, texto: str) -> bytes:
            hablado.append(texto)
            return b"ID3audio"

    class Extractor:
        def responder(self, pregunta: str, contexto: str) -> str:
            assert "ayudas de la página" in contexto
            return "Hola Ana Ficticia, TRAZA conecta comerciantes con apoyos."

    limpio.fijar(
        transcriptor=limpio.TranscriptorDePrueba(textos={audio: "soy Ana Ficticia, qué es esto exactamente"}),
        sintetizador=Sintetizador(),
        extractor=Extractor(),
    )
    canal = _Canal({"media_1": audio})
    rutas.atender_kapso(canal, _nota("wamid.v3", "media_1"))
    assert "Ana Ficticia" in canal.textos[0]  # por escrito, solo a la persona
    assert hablado == [rutas.VOZ_RESPUESTA_LIBRE]  # nada de la persona sale hacia la voz


def test_whatsapp_saludo_con_pregunta_responde_la_pregunta(limpio):
    canal = _Canal()
    rutas.atender_kapso(canal, _evento_texto("wamid.h1", "Hola, ¿qué hacen con mis datos?"))
    assert "seudónimo" in canal.textos[0]


def test_whatsapp_pide_registro_solo_con_una_orden():
    assert rutas._pide_registro("REGISTRARME") and rutas._pide_registro("Quiero registrarme")
    assert rutas._pide_registro("Hola, quiero registrarme")
    assert not rutas._pide_registro("¿Qué necesito para registrarme?")
    assert not rutas._pide_registro("no quiero registrar nada")


def test_whatsapp_registro_confirmado_vuelve_a_preguntas(limpio, monkeypatch: pytest.MonkeyPatch):
    canal = _Canal()
    rutas.atender_kapso(canal, _evento_texto("wamid.c1", "REGISTRARME"))
    assert list(rutas._MODO_KAPSO.values()) == ["registro"]
    monkeypatch.setattr(
        rutas, "procesar_evento_de_adaptador",
        lambda *a, **k: [{"procesado": True, "respuesta": "Su registro quedó guardado.", "fase": "confirmado"}],
    )
    rutas.atender_kapso(canal, _evento_texto("wamid.c2", "Sí, acepto"))
    assert rutas.REGISTRO_TERMINADO in canal.textos[-1] and rutas._MODO_KAPSO == {}


def test_whatsapp_registro_caido_no_atrapa_a_la_persona(limpio, monkeypatch: pytest.MonkeyPatch):
    def caido(*a: Any, **k: Any) -> Any:
        raise rutas.RegistroNoDisponible()

    monkeypatch.setattr(rutas, "procesar_evento_de_adaptador", caido)
    canal = _Canal()
    rutas.atender_kapso(canal, _evento_texto("wamid.n1", "REGISTRARME"))
    assert canal.textos[-1].startswith(rutas.REGISTRO_NO_DISPONIBLE_WA) and rutas._MODO_KAPSO == {}


def test_whatsapp_salir_repetido_no_se_responde_dos_veces(limpio):
    canal = _Canal()
    rutas.atender_kapso(canal, _evento_texto("wamid.x1", "REGISTRARME"))
    rutas.atender_kapso(canal, _evento_texto("wamid.x2", "Salir"))
    antes = len(canal.textos)
    rutas.atender_kapso(canal, _evento_texto("wamid.x2", "Salir"))
    assert len(canal.textos) == antes


def test_whatsapp_tope_por_numero(limpio, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(rutas, "MENSAJES_WHATSAPP_POR_HORA", 2)
    rutas.TOPE_WHATSAPP.reiniciar()
    canal = _Canal()
    for i in range(3):
        rutas.atender_kapso(canal, _evento_texto(f"wamid.t{i}", "¿Qué hacen con mis datos?"))
    assert canal.textos[-1] == rutas.DEMASIADOS


def test_whatsapp_voz_ilegible_pide_escribir(limpio):
    canal = _Canal({"media_2": b""})
    evento = {"message": {"id": "wamid.v2", "type": "audio", "from": TELEFONO, "audio": {"id": "media_2"}}}
    rutas.atender_kapso(canal, evento)
    assert canal.textos == [rutas.NO_ESCUCHE] and canal.audios == []


def test_enviar_audio_sube_multipart_y_envia_por_id():
    llamadas: list[dict[str, Any]] = []

    def transporte(url: str, cuerpo: bytes | None, cabeceras: dict[str, str], timeout: float) -> tuple[int, bytes]:
        llamadas.append({"url": url, "cuerpo": cuerpo or b"", "cabeceras": cabeceras})
        if url.endswith("/media"):
            return 200, b'{"id":"media_subido"}'
        return 200, b'{"messages":[{"id":"wamid.audio"}]}'

    mp3 = b"ID3" + b"\x00" * 40
    assert kapso.enviar_audio(TELEFONO, mp3, config=CFG, transporte=transporte) == "wamid.audio"
    subida, envio = llamadas
    assert subida["url"].endswith("/1000000000/media")
    assert subida["cabeceras"]["Content-Type"].startswith("multipart/form-data; boundary=")
    assert b'name="messaging_product"\r\n\r\nwhatsapp' in subida["cuerpo"] and mp3 in subida["cuerpo"]
    assert json.loads(envio["cuerpo"])["audio"] == {"id": "media_subido"}
    assert json.loads(envio["cuerpo"])["to"] == TELEFONO
