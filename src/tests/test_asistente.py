"""Don Dato (ADR 0015): ayuda por pantalla, ofertas por el puerto, voz con aviso y sin datos sensibles.

Corre con el backend JSON y la sesión simulada. Las ofertas usan el doble del puerto, con la
firma del contrato del módulo de ofertas.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.asistente import ayudas, contrato, ofertas, rutas
from app.modulos.conversacion import capacidades, proveedores
from app.modulos.entregas import contrato as entregas
from app.nucleo import datos
from app.nucleo.claims import ROL_COMERCIANTE, Claims
from app.nucleo.datos.protocolo import NoEncontrado, Prohibido, ValorInvalido


@pytest.fixture(autouse=True)
def limpio():
    rutas.TOPE.reiniciar()
    rutas.TOPE_VOZ.reiniciar()
    contrato._AUDIOS.clear()
    doble = ofertas.OfertasDePrueba()
    ofertas.fijar(doble)
    capacidades.fijar()
    yield doble
    capacidades.fijar()
    rutas.TOPE.reiniciar()


@pytest.fixture
def cliente():
    with TestClient(crear_app()) as c:
        yield c


def _cab(claims: Claims) -> dict[str, str]:
    cab = {"X-Traza-Usuario": str(claims.usuario_id), "X-Traza-Rol": claims.rol}
    if claims.organizacion_id:
        cab["X-Traza-Organizacion"] = str(claims.organizacion_id)
    return cab


def _visitante():
    return datos.sesion(Claims(usuario_id=uuid.uuid4(), organizacion_id=None, rol=ROL_COMERCIANTE))


# ------------------------------------------------------------------ ayudas por pantalla (CA-1 a CA-4, CA-7, CL-6)

@pytest.mark.parametrize("ruta", [p.ruta for p in ayudas.PANTALLAS])
def test_cada_pantalla_tiene_al_menos_tres_sugeridas_que_se_entienden(ruta):
    p = ayudas.POR_RUTA[ruta]
    rol = ROL_COMERCIANTE if ROL_COMERCIANTE in p.roles else ayudas.PUBLICO
    sugeridas = ayudas.sugeridas(p, rol)
    assert len(sugeridas) >= 3
    for pregunta in sugeridas:
        assert ayudas.elegir(p, rol, pregunta) is not None, pregunta


def test_comerciante_pregunta_por_su_qr_y_la_fuente_nombra_la_pantalla(personas):
    with datos.sesion(personas["comerciante_a"]) as s:
        r = contrato.responder(s, pantalla="comerciante/mi-registro", texto="¿qué es mi QR?")
    assert r["tema"] == "qr" and r["entendida"]
    assert r["fuente"] == "Ayuda de la pantalla Mi registro"


def test_comerciante_pregunta_como_va_su_entrega_y_recibe_solo_las_suyas(personas, ids):
    # Su entrega llega a "reportada" para que aparezca en Mis apoyos (no puede pasar con la lista vacía).
    entrega = ids.entregas[ids.juan]
    with datos.sesion(personas["entregador_a"]) as s:
        entregas.cambiar_estado(s, entrega, "en_camino")
        entregas.cambiar_estado(s, entrega, "reportada")
    with datos.sesion(personas["comerciante_a"]) as s:
        propias = entregas.mis_apoyos(s)
        r = contrato.responder(s, pantalla="comerciante/mi-registro", texto="¿Cómo va mi entrega?")
    assert propias and len(r["entregas"]) == len(propias)
    assert r["tema"] == ayudas.ESTADO_ENTREGA and r["privada"] is True
    assert [e["entidad"] for e in r["entregas"]] == [p["entidad"] for p in propias]
    assert r["entregas"][0]["estado"] == "Reportada como entregada"
    assert set().union(*(e.keys() for e in r["entregas"])) <= {"apoyo", "entidad", "fecha", "estado", "puede_reportar"}
    # Ninguna otra persona: cada fila corresponde a una entrega de su propia lectura de Mis apoyos.
    with datos.sesion(personas["entidad_a"]) as s:
        ajenas = [e for e in entregas.listar_entregas(s) if e["beneficiario_id"] != ids.juan]
    assert ajenas and len(r["entregas"]) < len(ajenas) + len(propias)


def test_reportar_lleva_a_la_misma_pantalla_sin_ejecutar_nada(personas):
    with datos.sesion(personas["comerciante_a"]) as s:
        antes = entregas.mis_apoyos(s)
        r = contrato.responder(s, pantalla="comerciante/mi-registro", texto="me faltó algo en la entrega, quiero reportar")
        despues = entregas.mis_apoyos(s)
    assert r["tema"] == "reportar"
    assert antes == despues  # Don Dato no escribe (CA-11)


def test_pregunta_sin_ayuda_lo_dice_y_sugiere():
    with _visitante() as s:
        r = contrato.responder(s, pantalla="observatorio/cifras", texto="receta de sancocho", publico=True)
    assert not r["entendida"] and r["parrafos"][-1] == contrato.NO_ENTENDI
    assert len(r["sugerencias"]) >= 3


def test_don_dato_responde_libre_con_el_proveedor_y_filtra_los_datos(personas):
    """Si ninguna ayuda curada coincide, el proveedor de lenguaje responde con el texto filtrado."""
    doble = capacidades.ExtractorDePrueba(respuesta_libre="Claro. Puede corregir su dirección en Mi registro.")
    capacidades.fijar(extractor=doble)
    with datos.sesion(personas["comerciante_a"]) as s:
        r = contrato.responder(
            s, pantalla="comerciante/mi-registro",
            texto="Mi cédula es 1144123456, ¿puedo cambiar mi dirección?",
        )
    assert r["entendida"] is True and r["tema"] == "libre"
    assert "Claro." in r["parrafos"][-1]
    assert doble.recibidos_libres
    assert "1144123456" not in doble.recibidos_libres[0][0]
    assert "cambiar mi dirección" in doble.recibidos_libres[0][0]


def test_sin_respuesta_libre_don_dato_sigue_diciendo_que_no_entendio(personas):
    capacidades.fijar(extractor=capacidades.ExtractorDePrueba())
    with datos.sesion(personas["comerciante_a"]) as s:
        r = contrato.responder(s, pantalla="comerciante/mi-registro", texto="receta de sancocho")
    assert r["entendida"] is False and r["parrafos"][-1] == contrato.NO_ENTENDI


def test_pantalla_desconocida_da_la_ayuda_general():
    with _visitante() as s:
        r = contrato.bienvenida(s, pantalla="entidad/jornadas", publico=True)
    assert r["pantalla"] == "general"


@pytest.mark.parametrize("quien", ["entregador_a", "entidad_a", "admin_a"])
def test_don_dato_no_atiende_al_entregador_ni_a_la_entidad(personas, quien):
    with datos.sesion(personas[quien]) as s:
        assert contrato.bienvenida(s, pantalla="entregador/mis-entregas")["disponible"] is False
        with pytest.raises(Prohibido):
            contrato.responder(s, pantalla="entregador/mis-entregas", texto="ayuda")


# ------------------------------------------------------------------ ofertas (CA-5, CA-6, CL-5)

def test_catalogo_de_ofertas_sin_datos_personales():
    with _visitante() as s:
        r = contrato.responder(s, pantalla="observatorio/cifras", texto="¿Qué ofertas de apoyo hay?", publico=True)
    assert r["tema"] == ayudas.OFERTAS_CATALOGO and r["ofertas"]
    assert all(set(o) == {"codigo", "nombre", "entidad", "lugar", "foco", "fuente", "fecha"} for o in r["ofertas"])


def test_comerciante_sin_negocio_recibe_el_catalogo_y_la_explicacion(limpio):
    with _visitante() as s:
        r = contrato.responder(s, pantalla="comerciante/mi-registro", texto="¿Qué oferta me puede servir?")
    assert "no encuentro un negocio" in r["parrafos"][0]
    assert r["ofertas"] and not any(o.get("posible") for o in r["ofertas"])
    assert limpio.consultados == []


def test_el_visitante_no_recibe_ofertas_posibles():
    with _visitante() as s:
        r = contrato.responder(s, pantalla="observatorio/cifras", texto="¿Qué oferta me puede servir?", publico=True)
    assert r["tema"] != ayudas.OFERTAS_POSIBLES


# ------------------------------------------------------------------ datos sensibles y validación (CA-10, CL-7)

def test_documento_celular_y_clave_se_retiran_y_se_avisa():
    with _visitante() as s:
        r = contrato.responder(s, pantalla="registro/chat", texto="mi cédula es 1.144.123.456 y mi celular 3001234567, cómo me registro", publico=True)
    texto = " ".join(r["parrafos"])
    assert "1.144.123.456" not in texto and "3001234567" not in texto
    assert r["parrafos"][0] == contrato.AVISO_RETIRADO and r["tema"] == "como_registro"


@pytest.mark.parametrize("texto", ["", "   ", "a" * 501])
def test_pregunta_vacia_o_larga_se_rechaza(texto):
    with _visitante() as s, pytest.raises(ValorInvalido):
        contrato.responder(s, pantalla=None, texto=texto, publico=True)


# ------------------------------------------------------------------ rutas, voz y tope (CA-8, CL-1, CL-3, CL-4)

def test_bienvenida_publica_sin_voz_no_ofrece_microfono(cliente):
    r = cliente.get("/api/asistente/bienvenida", params={"pantalla": "observatorio/cifras"})
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json()["voz_entrada"] is False and r.json()["aviso_voz"] is None


def test_con_voz_el_aviso_dice_proveedor_y_que_es_opcional(cliente):
    capacidades.fijar(transcriptor=capacidades.TranscriptorDePrueba())
    aviso = cliente.get("/api/asistente/bienvenida").json()["aviso_voz"]
    assert "Microsoft" in aviso and "no la conserva" in aviso and "opcional" in aviso


def test_nota_de_voz_se_transcribe_y_se_filtra(cliente):
    audio = b"nota-de-prueba"
    capacidades.fijar(transcriptor=capacidades.TranscriptorDePrueba(textos={audio: "cómo me registro, mi cédula 1144123456"}))
    r = cliente.post("/api/asistente/voz", content=audio, headers={"content-type": "audio/webm"})
    assert r.status_code == 200
    assert "1144123456" not in r.json()["texto"] and "registro" in r.json()["texto"]


def test_voz_apagada_o_audio_invalido_responde_legible(cliente):
    r = cliente.post("/api/asistente/voz", content=b"x", headers={"content-type": "audio/webm"})
    assert r.status_code == 422
    capacidades.fijar(transcriptor=capacidades.TranscriptorDePrueba())
    r = cliente.post("/api/asistente/voz", content=b"x", headers={"content-type": "text/plain"})
    assert r.status_code == 422 and "formato" in r.json()["detail"]


@pytest.mark.parametrize("quien", ["entregador_a", "entidad_a"])
def test_entregador_y_entidad_no_usan_la_voz(cliente, personas, quien):
    doble = capacidades.TranscriptorDePrueba(textos={b"n": "hola"})
    capacidades.fijar(transcriptor=doble)
    r = cliente.post("/api/asistente/voz", content=b"n", headers={"content-type": "audio/webm", **_cab(personas[quien])})
    assert r.status_code == 403 and doble.recibidos == []  # el audio no salió hacia el proveedor
    with datos.sesion(personas[quien]) as s, pytest.raises(Prohibido):
        contrato.transcribir_pregunta(s, audio=b"n", tipo_mime="audio/webm")
    assert doble.recibidos == []


def test_el_aviso_de_voz_pide_no_decir_datos_personales(cliente):
    capacidades.fijar(transcriptor=capacidades.TranscriptorDePrueba())
    aviso = cliente.get("/api/asistente/bienvenida").json()["aviso_voz"]
    assert "No diga su documento, su celular ni su clave" in aviso


def test_un_negocio_que_la_fuente_no_ve_no_detiene_el_cruce(personas, monkeypatch):
    class Parcial(ofertas.OfertasDePrueba):
        def ofertas_posibles_para(self, sesion, negocio_id):
            raise NoEncontrado("Negocio no encontrado.")
    ofertas.fijar(Parcial())
    with datos.sesion(personas["comerciante_a"]) as s:
        r = contrato.responder(s, pantalla="comerciante/mi-registro", texto="¿Qué oferta me puede servir?")
    assert r["ofertas"] and "Ninguna oferta vigente cruza" in r["parrafos"][0]


def test_integracion_con_el_contrato_real_de_oferta(personas):
    from app.modulos.oferta import contrato as oferta
    ofertas.fijar(oferta)
    with _visitante() as s:
        catalogo = contrato.responder(s, pantalla="observatorio/cifras", texto="¿Qué ofertas de apoyo hay?", publico=True)
    assert catalogo["ofertas"] and all(o["fuente"].startswith("http") and o["fecha"] for o in catalogo["ofertas"])
    with datos.sesion(personas["comerciante_a"]) as s:
        posibles = contrato.responder(s, pantalla="comerciante/mi-registro", texto="¿Qué oferta me puede servir?")
        reales = {o["codigo"] for o in oferta.listar_ofertas(s)}
    assert posibles["ofertas"] and all(o.get("posible") and o["motivos"] for o in posibles["ofertas"])
    assert {o["codigo"] for o in posibles["ofertas"]} <= reales


def test_entregador_recibe_403_por_http(cliente, personas):
    r = cliente.post("/api/asistente/preguntar", json={"pantalla": "entregador/mis-entregas", "texto": "ayuda"}, headers=_cab(personas["entregador_a"]))
    assert r.status_code == 403


def test_tope_de_preguntas_por_hora(cliente):
    for _ in range(rutas.PREGUNTAS_POR_HORA):
        assert cliente.post("/api/asistente/preguntar", json={"texto": "ayuda"}).status_code == 200
    r = cliente.post("/api/asistente/preguntar", json={"texto": "ayuda"})
    assert r.status_code == 429 and r.headers["retry-after"] == "60"


def test_tope_de_notas_de_voz_antes_de_leer(cliente):
    capacidades.fijar(transcriptor=capacidades.TranscriptorDePrueba(textos={b"n": "como me registro"}))
    for _ in range(rutas.NOTAS_DE_VOZ_POR_HORA):
        assert cliente.post("/api/asistente/voz", content=b"n", headers={"content-type": "audio/webm"}).status_code == 200
    r = cliente.post("/api/asistente/voz", content=b"n", headers={"content-type": "audio/webm"})
    assert r.status_code == 429


def test_oferta_con_nombres_cortos_y_varias_fuentes():
    o = ofertas.publica({"codigo": "X", "nombre": "N", "entidad": "E", "foco_etiqueta": "F", "lugar": "L",
                         "fuente": "https://a.gov.co/1 | https://b.gov.co/2", "fecha": "2026-12-12"})
    assert o == {"codigo": "X", "nombre": "N", "entidad": "E", "lugar": "L", "foco": "F", "fuente": "https://a.gov.co/1", "fecha": "2026-12-12"}


# ------------------------------------------------------------------ voz de salida con Azure (ADR 0015)

def test_don_dato_habla_solo_texto_curado(cliente, personas, ids):
    s_doble = capacidades.SintetizadorDePrueba()
    capacidades.fijar(sintetizador=s_doble)
    contrato._AUDIOS.clear()
    assert cliente.get("/api/asistente/bienvenida").json()["voz_salida"] is True
    r = cliente.post("/api/asistente/hablar", json={"pantalla": "comerciante/mi-registro", "tema": ayudas.ESTADO_ENTREGA},
                     headers=_cab(personas["comerciante_a"]))
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content.startswith(b"ID3")
    # Lo que sale hacia el proveedor es el texto curado del tema, no las entregas de Juan.
    [texto] = s_doble.recibidos
    tema = next(t for t in ayudas.POR_RUTA["comerciante/mi-registro"].temas if t.id == ayudas.ESTADO_ENTREGA)
    assert texto == " ".join([tema.titulo + ".", *tema.parrafos])
    # El mismo texto se sirve desde la caché: no vuelve a salir.
    cliente.post("/api/asistente/hablar", json={"pantalla": "comerciante/mi-registro", "tema": ayudas.ESTADO_ENTREGA},
                 headers=_cab(personas["comerciante_a"]))
    assert len(s_doble.recibidos) == 1


def test_saludo_hablado_y_tema_inexistente(cliente):
    capacidades.fijar(sintetizador=capacidades.SintetizadorDePrueba())
    contrato._AUDIOS.clear()
    assert cliente.post("/api/asistente/hablar", json={"pantalla": "observatorio/cifras"}).status_code == 200
    assert cliente.post("/api/asistente/hablar", json={"pantalla": "observatorio/cifras", "tema": "no-existe"}).status_code == 422


def test_sin_llave_no_habla_y_entregador_no_usa_la_voz(cliente, personas):
    assert cliente.get("/api/asistente/bienvenida").json()["voz_salida"] is False
    assert cliente.post("/api/asistente/hablar", json={"pantalla": "observatorio/cifras"}).status_code == 422
    capacidades.fijar(sintetizador=capacidades.SintetizadorDePrueba())
    r = cliente.post("/api/asistente/hablar", json={"pantalla": "entregador/mis-entregas"}, headers=_cab(personas["entregador_a"]))
    assert r.status_code == 403


def test_sintetizador_azure_usa_gonzalo_es_co_y_mp3():
    enviado = {}

    def transporte(url, cuerpo, cabeceras, timeout):
        enviado.update(url=url, cuerpo=cuerpo.decode("utf-8"), cabeceras=cabeceras)
        return 200, b"ID3audio"

    s = proveedores.SintetizadorAzureSpeech(llave="x", region="eastus2", transporte=transporte)
    assert s.sintetizar("Hola & bienvenido <a usted>") == b"ID3audio"
    assert enviado["url"] == "https://eastus2.tts.speech.microsoft.com/cognitiveservices/v1"
    assert 'name="es-CO-GonzaloNeural"' in enviado["cuerpo"] and "xml:lang='es-CO'" in enviado["cuerpo"]
    assert "&amp;" in enviado["cuerpo"] and "&lt;a usted&gt;" in enviado["cuerpo"]
    assert enviado["cabeceras"]["X-Microsoft-OutputFormat"] == "audio-24khz-48kbitrate-mono-mp3"
    assert enviado["cabeceras"]["Content-Type"] == "application/ssml+xml"
