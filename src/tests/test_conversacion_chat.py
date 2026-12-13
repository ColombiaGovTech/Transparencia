"""Registro conversacional por chat (issue #23, Parte 1): motor, filtro, capacidades y rutas.

Corre con el backend JSON. El registro lo crea el motor único por `registro.contrato`; aquí se
usa un doble con su misma forma (PR #65) y, si el contrato real ya expone sus funciones, una
prueba de punta a punta contra él.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.conversacion import almacen, capacidades, contrato, filtro, motor, puerta, rutas
from app.modulos.registro import contrato as registro_contrato
from app.nucleo import datos
from app.nucleo.claims import Claims

CIUDADES = ["Cali", "Pereira", "Manizales"]
BARRIOS = {
    "Cali": [{"codigo": "CALI-SAN-ANTONIO", "nombre": "San Antonio"}, {"codigo": "CALI-GRANADA", "nombre": "Granada"}],
    "Pereira": [{"codigo": "PEI-CENTRO", "nombre": "Centro"}],
    "Manizales": [{"codigo": "MZL-CHIPRE", "nombre": "Chipre"}],
}
AFECTACIONES = [
    {"codigo": "local_destruido", "etiqueta": "Local destruido o inutilizable"},
    {"codigo": "inventario_perdido", "etiqueta": "Inventario perdido"},
    {"codigo": "equipos_danados", "etiqueta": "Equipos o herramientas dañados"},
    {"codigo": "perdida_ingresos", "etiqueta": "Pérdida de ingresos"},
]
OBLIGATORIOS = ["nombre", "nombre_negocio", "ciudad", "barrio", "direccion", "afectaciones", "telefono"]
AVISO_TRATAMIENTO = "Aviso de tratamiento de datos (FICTICIO)."


class PuertaDePrueba:
    """Doble del registro con la forma del contrato del PR #65."""

    def __init__(self) -> None:
        self.confirmados: list[dict[str, Any]] = []

    def campos(self) -> dict[str, Any]:
        return {
            "ciudades": CIUDADES, "barrios": BARRIOS, "afectaciones": AFECTACIONES, "necesidades": [],
            "tipos_documento": [{"codigo": "CC", "etiqueta": "Cédula de ciudadanía (CC)"}],
            "obligatorios": OBLIGATORIOS, "etiquetas": {}, "aviso_tratamiento": {"version": "v1", "texto": AVISO_TRATAMIENTO},
        }

    def validar(self, campos: dict[str, Any]) -> dict[str, str]:
        errores = {c: "Falta." for c in OBLIGATORIOS if not campos.get(c)}
        if campos.get("barrio") and campos["barrio"] not in {b["codigo"] for b in BARRIOS.get(campos.get("ciudad"), [])}:
            errores["barrio"] = "El barrio no corresponde a la ciudad."
        if campos.get("telefono") and len(str(campos["telefono"])) != 10:
            errores["telefono"] = "El celular tiene 10 dígitos."
        return errores

    def confirmar(self, sesion, campos, *, canal, clave_idempotencia):
        if self.validar(campos):
            return {"estado": "invalido", "errores": self.validar(campos), "mensaje": "Faltan datos."}
        previo = next((c for c in self.confirmados if c["clave"] == clave_idempotencia), None)
        if previo:
            return {"estado": "duplicado_idempotente", "beneficiario_id": previo["id"], "qr_emitido": True}
        nuevo = {"id": str(uuid.uuid4()), "clave": clave_idempotencia, "campos": dict(campos), "canal": canal}
        self.confirmados.append(nuevo)
        return {"estado": "creado", "beneficiario_id": nuevo["id"], "zona_codigo": "CALI-001", "qr_emitido": True}


TEXTO_COMPLETO = "Soy Ana Ficticia, tengo la Tienda La Esquina Ficticia en San Antonio, Cali, calle 5 # 4-20. Se me cayó el local."
SUGERENCIAS_COMPLETAS = {
    "nombre": "Ana Ficticia", "nombre_negocio": "Tienda La Esquina Ficticia", "ciudad": "Cali",
    "barrio": "San Antonio", "direccion": "calle 5 # 4-20", "afectaciones": ["local_destruido"],
}
AUDIO = b"OggS" + bytes(range(256)) * 4


@pytest.fixture
def doble():
    almacen.limpiar()
    rutas.TOPE.reiniciar()
    p = PuertaDePrueba()
    anterior = puerta.activa()
    puerta.fijar(p)
    yield p
    puerta.fijar(anterior)
    capacidades.fijar()
    almacen.limpiar()


@pytest.fixture
def sesion():
    with datos.sesion(Claims(usuario_id=uuid.uuid4(), organizacion_id=None, rol="comerciante")) as s:
        yield s


def con_ia(extractor=None, transcriptor=None):
    capacidades.fijar(extractor=extractor, transcriptor=transcriptor)


def preguntas(fila) -> list[str]:
    return [m["texto"] for m in fila["mensajes"] if m["de"] == "traza"]


def valores(fila) -> dict[str, str]:
    return {c["campo"]: c["valor"] for c in fila["campos"]}


def abrir_con_ia(sesion, ext, transcriptor=None) -> str:
    con_ia(ext, transcriptor)
    fila = contrato.iniciar_conversacion(sesion)
    contrato.responder_aviso(sesion, conversacion_id=fila["conversacion_id"], acepta=True)
    return fila["conversacion_id"]


# ------------------------------------------------------------------ filtro (CA-12)

@pytest.mark.parametrize("texto,prohibidos", [
    ("Mi cédula es 1.000.000.123 y mi celular 310 555 0101", ("1.000.000.123", "310 555 0101")),
    ("cc 1000000123, cel +57 3105550101", ("1000000123", "3105550101")),
    ("mi clave es 482913", ("482913",)),
    ("documento 52345678", ("52345678",)),
    ("mi cédula es 10 23 45 67 89", ("10 23 45 67 89", "89")),  # dictada en pares
    ("la clave 4 8 2 9 1 3", ("4 8 2 9 1 3",)),  # cifra por cifra
    ("llámeme al (310) 555 0101", ("555 0101",)),
    ("cédula 16'123.456", ("123.456", "16'123")),
])
def test_el_filtro_retira_documento_telefono_y_clave(texto, prohibidos):
    limpio = filtro.retirar_sensibles(texto).texto
    for p in prohibidos:
        assert p not in limpio


def test_un_monto_se_retira_sin_regañar_y_una_cedula_anunciada_si_se_explica():
    monto = filtro.retirar_sensibles("perdí 5.000.000 de pesos en mercancía")
    assert "5.000.000" not in monto.texto and monto.anunciado is False
    assert filtro.retirar_sensibles("mi cédula es 1000000123").anunciado is True


def test_el_filtro_conserva_una_direccion_y_propone_el_celular():
    f = filtro.retirar_sensibles("Calle 5 # 34-12, barrio Granada, cel 3105550101")
    assert "Calle 5 # 34-12" in f.texto
    assert f.telefono == "3105550101"


# ------------------------------------------------------------------ aviso previo (CA-8, CA-13, CA-14)

def test_el_aviso_nombra_los_proveedores_de_texto_y_de_voz(doble, sesion):
    con_ia(capacidades.ExtractorDePrueba(), capacidades.TranscriptorDePrueba())
    texto = contrato.aviso_previo(sesion)["texto"]
    assert "Anthropic" in texto and "Microsoft (Azure AI Speech)" in texto
    assert "Estados Unidos" not in texto
    assert "TRAZA no guarda el audio" in texto and "campo por campo" in texto


def test_sin_llave_de_voz_el_aviso_dice_que_se_puede_escribir(doble, sesion):
    con_ia(capacidades.ExtractorDePrueba(), None)
    aviso = contrato.aviso_previo(sesion)
    assert aviso["voz"]["activa"] is False
    assert "no recibe audio" in aviso["texto"] and "Microsoft" not in aviso["texto"]


def test_sin_ninguna_capacidad_el_chat_pregunta_campo_por_campo(doble, sesion):
    con_ia()
    fila = contrato.iniciar_conversacion(sesion)
    assert fila["fase"] == motor.FASE_RECOGIENDO
    assert fila["pregunta"]["campo"] == "nombre"


def test_nada_se_procesa_antes_de_responder_el_aviso(doble, sesion):
    ext = capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS)
    con_ia(ext)
    fila = contrato.iniciar_conversacion(sesion)
    assert fila["fase"] == motor.FASE_AVISO
    fila = contrato.procesar_mensaje(sesion, conversacion_id=fila["conversacion_id"], texto=TEXTO_COMPLETO)
    assert ext.recibidos == []
    assert preguntas(fila)[-1] == motor.MENSAJE_TEXTO_GUARDADO


# ------------------------------------------------------------------ recorrido con extracción

def test_un_mensaje_completo_solo_deja_por_preguntar_lo_que_falta(doble, sesion):
    """CA-1 y CA-2: con nombre, negocio, ciudad, barrio, dirección y afectación, solo pregunta el teléfono."""
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS))
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=TEXTO_COMPLETO)
    assert fila["pregunta"]["campo"] == "telefono"
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="3105550101")
    assert fila["pregunta"]["campo"] == "tipo_documento"
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="CC 123456789")
    assert fila["fase"] == motor.FASE_RESUMEN and fila["pregunta"] is None
    assert "Este es su resumen" in preguntas(fila)[-1]


def test_lo_que_no_se_dijo_queda_vacio_y_se_pregunta(doble, sesion):
    """CA-3: sin barrio ni dirección, y con una ciudad fuera del catálogo, nada se supone."""
    sugeridas = {"nombre": "Ana Ficticia", "nombre_negocio": "Tienda Ficticia", "ciudad": "Bogotá", "afectaciones": ["inventario_perdido"]}
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=sugeridas))
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Soy Ana, perdí el inventario de mi tienda")
    v = valores(fila)
    assert v["ciudad"] == "sin dato" and v["barrio"] == "sin dato" and v["direccion"] == "sin dato"
    assert fila["pregunta"]["campo"] == "ciudad"


def test_corregir_escribiendo_actualiza_el_resumen_y_vuelve_a_pedir_confirmacion(doble, sesion):
    """CA-4."""
    ext = capacidades.ExtractorDePrueba(
        respuestas={"Pereira": {"ciudad": "Pereira", "barrio": "Centro"}}, por_defecto=SUGERENCIAS_COMPLETAS,
    )
    cid = abrir_con_ia(sesion, ext)
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=TEXTO_COMPLETO)
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="3105550101")
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="CC 123456789")
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Me equivoqué, el negocio está en el Centro de Pereira")
    assert valores(fila)["ciudad"] == "Pereira" and valores(fila)["barrio"] == "Centro"
    assert fila["fase"] == motor.FASE_RESUMEN and motor.MENSAJE_RESUMEN_FINAL in preguntas(fila)[-1]


def test_no_hay_registro_hasta_aceptar_el_aviso_y_confirmar(doble, sesion):
    """CA-5: el resumen sin confirmar no crea nada; con el aviso aceptado se crea una sola vez."""
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS))
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=TEXTO_COMPLETO)
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="3105550101")
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="CC 123456789")
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="confirmar")
    assert fila["fase"] == motor.FASE_TRATAMIENTO and AVISO_TRATAMIENTO in preguntas(fila)[-1]
    assert fila["aviso_tratamiento"]["texto"] == AVISO_TRATAMIENTO
    assert doble.confirmados == []
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="no")
    assert fila["fase"] == motor.FASE_RESUMEN and doble.confirmados == []
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="confirmar")
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="sí", clave_idempotencia="m-final")
    assert fila["fase"] == motor.FASE_CONFIRMADO and fila["resultado"]["qr_emitido"] is True
    assert len(doble.confirmados) == 1 and doble.confirmados[0]["canal"] == "chat"
    assert doble.confirmados[0]["campos"]["telefono"] == "3105550101"


def test_el_aviso_de_tratamiento_explica_en_palabras_simples_y_cierra_con_una_pregunta_clara(doble, sesion):
    """Estilo EASD100: primero lo que entendemos, luego el aviso completo y una pregunta simple."""
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS))
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=TEXTO_COMPLETO)
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="3105550101")
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="CC 123456789")
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="confirmar")
    mensaje = preguntas(fila)[-1]
    assert "Antes de guardar" in mensaje and "Usted decide" in mensaje
    assert "aviso completo" in mensaje and AVISO_TRATAMIENTO in mensaje
    assert "¿Está de acuerdo con que guardemos sus datos" in mensaje
    assert motor.MENSAJE_PEDIR_TRATAMIENTO in mensaje


def test_el_aviso_previo_ofrece_la_salida_sin_asistentes_en_lenguaje_cercano(doble, sesion):
    con_ia(capacidades.ExtractorDePrueba(), capacidades.TranscriptorDePrueba())
    texto = contrato.aviso_previo(sesion)["texto"]
    assert "Le ayudo a registrarse" in texto
    assert "¿Seguimos?" in texto
    assert "campo por campo" in texto


def test_confirmar_por_la_funcion_exige_aceptar_el_tratamiento(doble, sesion):
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS))
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=TEXTO_COMPLETO)
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="3105550101")
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="CC 123456789")
    with pytest.raises(contrato.ValorInvalido):
        contrato.confirmar(sesion, conversacion_id=cid, acepta_tratamiento=False, clave_idempotencia="c-1")
    fila = contrato.confirmar(sesion, conversacion_id=cid, acepta_tratamiento=True, clave_idempotencia="c-1")
    assert fila["fase"] == motor.FASE_CONFIRMADO
    contrato.confirmar(sesion, conversacion_id=cid, acepta_tratamiento=True, clave_idempotencia="c-1")
    assert len(doble.confirmados) == 1


def test_documento_telefono_y_clave_no_llegan_al_modelo(doble, sesion):
    """CA-12: el texto que recibe el modelo ya no los trae; el celular se propone en el resumen."""
    ext = capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS)
    cid = abrir_con_ia(sesion, ext)
    fila = contrato.procesar_mensaje(
        sesion, conversacion_id=cid,
        texto=f"{TEXTO_COMPLETO} Mi cédula es 1.000.000.123, mi celular 310 555 0101 y mi clave es 482913.",
    )
    enviado = " ".join(ext.recibidos)
    for prohibido in ("1.000.000.123", "1000000123", "310 555 0101", "3105550101", "482913"):
        assert prohibido not in enviado
    assert motor.MENSAJE_SENSIBLE_RETIRADO in preguntas(fila)
    assert fila["pregunta"]["campo"] == "tipo_documento"
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="CC 1000000123")
    assert fila["fase"] == motor.FASE_RESUMEN  # el celular hallado completó lo obligatorio
    assert all("1000000123" not in m["texto"].replace(".", "") for m in fila["mensajes"])


def test_si_rechaza_el_aviso_nada_va_al_modelo(doble, sesion):
    """CL-11."""
    ext = capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS)
    con_ia(ext)
    fila = contrato.iniciar_conversacion(sesion)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=fila["conversacion_id"], texto="no")
    fila = contrato.procesar_mensaje(sesion, conversacion_id=fila["conversacion_id"], texto="Ana Ficticia")
    assert ext.recibidos == []
    assert fila["pregunta"]["campo"] == "nombre_negocio"


def test_si_el_modelo_cae_sigue_campo_por_campo(doble, sesion):
    """CL-9."""
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(falla=True))
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Hola")
    assert motor.MENSAJE_EXTRACCION_CAIDA in preguntas(fila)
    assert fila["capacidades"]["extraccion"] is False and fila["pregunta"]["campo"] == "nombre"


# ------------------------------------------------------------------ campo por campo, sin IA (CA-13)

def test_campo_por_campo_completa_el_mismo_resumen(doble, sesion):
    con_ia()
    cid = contrato.iniciar_conversacion(sesion)["conversacion_id"]
    for respuesta in ("Ana Ficticia", "Tienda Ficticia", "en cali", "San Antonio", "Calle 5 # 4-20", "se me dañaron los equipos", "3105550101", "CC 123456789"):
        fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=respuesta)
    assert fila["fase"] == motor.FASE_RESUMEN
    assert valores(fila)["barrio"] == "San Antonio" and valores(fila)["afectaciones"] == "Equipos o herramientas dañados"


def test_sin_ia_se_corrige_escribiendo_campo_y_valor(doble, sesion):
    con_ia()
    cid = contrato.iniciar_conversacion(sesion)["conversacion_id"]
    for respuesta in ("Ana Ficticia", "Tienda Ficticia", "Cali", "Granada", "Calle 5", "perdí el inventario", "3105550101", "CC 123456789"):
        contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=respuesta)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="dirección: Carrera 8 # 10-20")
    assert valores(fila)["direccion"] == "Carrera 8 # 10-20"


def test_un_valor_fuera_del_catalogo_se_vuelve_a_preguntar(doble, sesion):
    con_ia()
    cid = contrato.iniciar_conversacion(sesion)["conversacion_id"]
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Ana Ficticia")
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Tienda Ficticia")
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Medellín")
    assert fila["pregunta"]["campo"] == "ciudad"
    assert [o["codigo"] for o in fila["pregunta"]["opciones"]] == CIUDADES


# ------------------------------------------------------------------ audio (CA-9, CA-10, CA-11, CL-1, CL-2)

def test_el_audio_sigue_el_mismo_flujo_que_el_texto_con_un_transcriptor_de_prueba(doble, sesion):
    """CA-11: un transcriptor que cumple la interfaz reemplaza al real sin tocar el motor de registro."""
    t = capacidades.TranscriptorDePrueba(textos={AUDIO: TEXTO_COMPLETO})
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS), t)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, audio=AUDIO, tipo_mime="audio/ogg; codecs=opus")
    assert fila["pregunta"]["campo"] == "telefono"
    assert t.recibidos == [(len(AUDIO), "audio/ogg", "es-CO")]


def test_la_transcripcion_queda_auditada_sin_su_contenido(doble, sesion):
    """CA-9: la auditoría guarda proveedor y duración, no el texto ni el audio."""
    t = capacidades.TranscriptorDePrueba(textos={AUDIO: TEXTO_COMPLETO})
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS), t)
    contrato.procesar_mensaje(sesion, conversacion_id=cid, audio=AUDIO, tipo_mime="audio/ogg")
    # Un comerciante no lee la auditoría (solo un admin de su organización): se lee el almacén JSON.
    asientos = [a for a in datos.almacen()._auditoria if a.get("accion") == "conversacion.transcripcion"]
    assert len(asientos) == 1
    texto = str(asientos[0])
    assert "Transcriptor de prueba" in texto and "Ana Ficticia" not in texto and "OggS" not in texto


def test_un_fallo_pasajero_de_voz_se_reintenta(doble, sesion, monkeypatch):
    esperas: list[float] = []
    monkeypatch.setattr(capacidades.time, "sleep", esperas.append)
    t = capacidades.TranscriptorDePrueba(textos={AUDIO: TEXTO_COMPLETO}, fallos_restantes=2)
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS), t)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, audio=AUDIO, tipo_mime="audio/ogg")
    assert esperas == [0.5, 1.0] and fila["pregunta"]["campo"] == "telefono"


def test_si_la_voz_sigue_caida_pide_el_dato_por_texto_y_conserva_lo_recibido(doble, sesion, monkeypatch):
    """CA-10."""
    monkeypatch.setattr(capacidades.time, "sleep", lambda s: None)
    t = capacidades.TranscriptorDePrueba(fallos_restantes=9)
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS), t)
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=TEXTO_COMPLETO)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, audio=AUDIO, tipo_mime="audio/ogg")
    assert preguntas(fila)[-1] == contrato.MENSAJE_VOZ_CAIDA
    assert valores(fila)["nombre"] == "Ana Ficticia"


@pytest.mark.parametrize("audio,tipo,esperado", [
    (b"x" * (capacidades.MAXIMO_BYTES_AUDIO + 1), "audio/ogg", "demasiado largo"),
    (AUDIO, "video/mp4", "formato"),
])
def test_un_audio_largo_o_de_otro_formato_ofrece_escribir(doble, sesion, audio, tipo, esperado):
    """CL-2."""
    t = capacidades.TranscriptorDePrueba()
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(), t)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, audio=audio, tipo_mime=tipo)
    assert esperado in preguntas(fila)[-1] and t.recibidos == []


def test_un_audio_vacio_no_se_envia_al_proveedor():
    with pytest.raises(capacidades.AudioNoAdmitido):
        capacidades.validar_audio(b"", "audio/ogg")


def test_un_audio_sin_voz_pide_repetir_y_no_inventa(doble, sesion):
    """CL-1."""
    t = capacidades.TranscriptorDePrueba(textos={AUDIO: "   "})
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS), t)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, audio=AUDIO, tipo_mime="audio/webm")
    assert preguntas(fila)[-1] == contrato.MENSAJE_AUDIO_VACIO
    assert all(c["valor"] == "sin dato" for c in fila["campos"])


def test_sin_voz_activa_el_chat_no_procesa_audio(doble, sesion):
    cid = abrir_con_ia(sesion, capacidades.ExtractorDePrueba(), None)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, audio=AUDIO, tipo_mime="audio/ogg")
    assert preguntas(fila)[-1] == contrato.MENSAJE_SIN_VOZ


# ------------------------------------------------------------------ idempotencia y privacidad de la vista

def test_el_mismo_mensaje_repetido_no_se_procesa_dos_veces(doble, sesion):
    con_ia()
    cid = contrato.iniciar_conversacion(sesion)["conversacion_id"]
    primera = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Ana Ficticia", clave_idempotencia="m-1")
    segunda = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Ana Ficticia", clave_idempotencia="m-1")
    assert primera == segunda
    assert len(contrato.obtener_conversacion(sesion, cid)["mensajes"]) == len(primera["mensajes"])


def test_el_documento_completo_no_queda_en_la_vista_ni_en_los_mensajes(doble, sesion):
    con_ia()
    cid = contrato.iniciar_conversacion(sesion)["conversacion_id"]
    fila = contrato.corregir_campo(sesion, conversacion_id=cid, campo="numero_documento", valor="1000099999")
    assert "1000099999" not in str(fila) and "terminado en 999" in str(fila)


def test_el_consentimiento_exige_si_acepto_o_confirmo(doble, sesion):
    ext = capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS)
    con_ia(ext)
    cid = contrato.iniciar_conversacion(sesion)["conversacion_id"]
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="ok")
    assert fila["fase"] == motor.FASE_AVISO
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="acepto")
    assert fila["fase"] == motor.FASE_RECOGIENDO and fila["capacidades"]["extraccion"] is True


def test_la_vista_nunca_trae_la_clave(doble, sesion):
    con_ia()
    cid = contrato.iniciar_conversacion(sesion)["conversacion_id"]
    fila = contrato.corregir_campo(sesion, conversacion_id=cid, campo="clave", valor="482913")
    assert "482913" not in str(fila)


# ------------------------------------------------------------------ rutas HTTP

@pytest.fixture
def api(doble):
    with TestClient(crear_app()) as cliente:
        yield cliente


def test_rutas_de_punta_a_punta(api, doble):
    con_ia(capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS))
    assert api.get("/api/conversacion/aviso").json()["extraccion"]["activa"] is True
    r = api.post("/api/conversacion/conversaciones", json={})
    assert r.status_code == 201 and r.headers["cache-control"] == "no-store"
    cid = r.json()["conversacion_id"]
    api.post("/api/conversacion/aviso", json={"acepta": True}, headers={"X-Traza-Conversacion": cid})
    api.post("/api/conversacion/mensajes", json={"texto": TEXTO_COMPLETO}, headers={"X-Traza-Conversacion": cid})
    fila = api.post("/api/conversacion/mensajes", json={"texto": "3105550101"}, headers={"X-Traza-Conversacion": cid}).json()
    fila = api.post("/api/conversacion/mensajes", json={"texto": "CC 123456789"}, headers={"X-Traza-Conversacion": cid}).json()
    assert fila["fase"] == "resumen"
    sin_clave = api.post("/api/conversacion/confirmacion", json={"acepta_tratamiento": True}, headers={"X-Traza-Conversacion": cid})
    assert sin_clave.status_code == 422
    ok = api.post(
        "/api/conversacion/confirmacion", json={"acepta_tratamiento": True},
        headers={"Idempotency-Key": "clave-de-prueba-1", "X-Traza-Conversacion": cid},
    )
    assert ok.status_code == 200 and ok.json()["fase"] == "confirmado"
    ajena = api.post("/api/conversacion/mensajes", json={"texto": "hola"}, headers={"X-Traza-Conversacion": str(uuid.uuid4())})
    assert ajena.status_code == 404
    assert api.post("/api/conversacion/mensajes", json={"texto": "hola"}).status_code == 422  # sin cabecera
    assert all("{" not in ruta for ruta in api.app.openapi()["paths"] if ruta.startswith("/api/conversacion"))  # sin id en la dirección


def test_audio_como_cuerpo_crudo_sin_tocar_disco(api, doble):
    t = capacidades.TranscriptorDePrueba(textos={AUDIO: TEXTO_COMPLETO})
    con_ia(capacidades.ExtractorDePrueba(por_defecto=SUGERENCIAS_COMPLETAS), t)
    cid = api.post("/api/conversacion/conversaciones", json={}).json()["conversacion_id"]
    api.post("/api/conversacion/aviso", json={"acepta": True}, headers={"X-Traza-Conversacion": cid})
    r = api.post("/api/conversacion/audio", content=AUDIO, headers={"X-Traza-Conversacion": cid, "Content-Type": "audio/ogg"})
    assert r.status_code == 200 and r.json()["pregunta"]["campo"] == "telefono"
    grande = api.post(
        "/api/conversacion/audio", content=b"x" * (capacidades.MAXIMO_BYTES_AUDIO + 10),
        headers={"X-Traza-Conversacion": cid, "Content-Type": "audio/ogg"},
    )
    assert "demasiado largo" in grande.json()["mensajes"][-1]["texto"]


def test_tope_de_mensajes_por_cliente(api, doble):
    """CL-12: 60 mensajes por hora por cliente; contando la apertura, el mensaje 60 ya no pasa."""
    con_ia()
    cid = api.post("/api/conversacion/conversaciones", json={}).json()["conversacion_id"]
    estados = [api.post("/api/conversacion/mensajes", json={"texto": "hola"}, headers={"X-Traza-Conversacion": cid}).status_code for _ in range(60)]
    assert estados[0] == 200 and estados[58] == 200 and estados[59] == 429


def test_sin_el_contrato_de_registro_el_chat_lo_dice(api):
    if callable(getattr(registro_contrato, "campos_del_registro", None)):
        pytest.skip("El contrato de registro ya expone sus funciones (PR #65).")
    puerta.fijar(puerta.PuertaPorContrato())
    r = api.post("/api/conversacion/conversaciones", json={})
    assert r.status_code == 503 and "formulario web" in r.json()["detail"]


def test_de_punta_a_punta_con_el_motor_real_de_registro(api):
    """Con el contrato del PR #65: el chat crea el registro con el motor único (CA-5, CA-15)."""
    if not callable(getattr(registro_contrato, "confirmar_registro_de_canal", None)):
        pytest.skip("Falta el contrato de registro del PR #65.")
    puerta.fijar(puerta.PuertaPorContrato())
    con_ia()
    catalogo = puerta.activa().campos()
    ciudad = catalogo["ciudades"][0]
    barrio = catalogo["barrios"][ciudad][0]
    afectacion = catalogo["afectaciones"][0]
    cid = api.post("/api/conversacion/conversaciones", json={}).json()["conversacion_id"]
    for respuesta in ("Ana Ficticia Chat", "Tienda Chat Ficticia", ciudad, barrio["nombre"], "Calle 1 # 2-3", afectacion["etiqueta"], "3105559999"):
        fila = api.post("/api/conversacion/mensajes", json={"texto": respuesta}, headers={"X-Traza-Conversacion": cid}).json()
    assert fila["pregunta"]["campo"] == "tipo_documento", fila["mensajes"][-1]
    # La creación exige el documento: se declara en su campo propio y luego aparece el resumen.
    api.post("/api/conversacion/campos", json={"campo": "tipo_documento", "valor": "CC"}, headers={"X-Traza-Conversacion": cid})
    fila = api.post("/api/conversacion/campos", json={"campo": "numero_documento", "valor": "1000099999"}, headers={"X-Traza-Conversacion": cid}).json()
    assert fila["fase"] == "resumen", fila["mensajes"][-1]
    fila = api.post(
        "/api/conversacion/confirmacion", json={"acepta_tratamiento": True},
        headers={"Idempotency-Key": "real-0001", "X-Traza-Conversacion": cid},
    ).json()
    assert fila["fase"] == "confirmado", fila["mensajes"][-1]
    assert fila["resultado"]["beneficiario_id"]

def test_en_whatsapp_se_pide_la_clave_para_poder_volver_a_entrar(doble, sesion):
    """Quien se registra por WhatsApp entra luego con su teléfono y esa clave."""
    con_ia()
    fila = contrato.iniciar_conversacion(sesion, canal="whatsapp")
    cid = fila["conversacion_id"]
    contrato.responder_aviso(sesion, conversacion_id=cid, acepta=False)
    for respuesta in (
        "Ana Ficticia", "Tienda Ficticia", "Cali", "San Antonio", "Calle 1 # 2-3",
        "Se me cayó el local", "3105559999", "CC 1000099999",
    ):
        fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=respuesta)
    assert fila["pregunta"]["campo"] == "clave"
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="482913")
    assert fila["pregunta"]["campo"] == "clave_confirmacion"
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="482913")
    assert fila["fase"] == motor.FASE_RESUMEN
