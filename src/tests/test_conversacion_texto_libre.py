"""Texto libre en el chat de registro (WhatsApp, Telegram y formulario comparten motor).

Sin esta regla, quien escribe de corrido lo que le pasó a su negocio se quedaba en un loop: el
aviso previo repetía «responda sí o no» y el motor volvía a pedir el barrio una y otra vez.
"""

from __future__ import annotations

import uuid

import pytest

from app.modulos.conversacion import almacen, capacidades, contrato, motor, puerta, rutas
from app.nucleo import datos
from app.nucleo.claims import Claims
from tests.test_conversacion_chat import (  # noqa: F401
    PuertaDePrueba,
    abrir_con_ia,
    con_ia,
    preguntas,
    valores,
)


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


class ExtractorVacio:
    """Proveedor que no entiende nada: prueba el camino sin ayuda del modelo."""

    proveedor = "Anthropic"
    pais = "Estados Unidos"

    def extraer(self, texto, catalogo):
        from app.modulos.conversacion.capacidades import Extraccion

        return Extraccion(campos={}, inference_geo=None)

    def responder(self, texto, contexto):
        return None


PARRAFO = (
    "Hola, tengo una tienda de abarrotes en el barrio San Antonio, Cali. "
    "Se me cayó el local y perdí la mercancía."
)


def test_el_texto_libre_antes_del_permiso_se_guarda_y_se_lee_al_aceptar(doble, sesion):
    con_ia(ExtractorVacio())
    fila = contrato.iniciar_conversacion(sesion)
    cid = fila["conversacion_id"]

    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=PARRAFO)
    assert fila["fase"] == motor.FASE_AVISO
    assert motor.MENSAJE_TEXTO_GUARDADO in preguntas(fila)[-1]
    # Escribir otra vez no repite el recordatorio: solo guarda.
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Vendo granos y aseo.")
    assert preguntas(fila).count(motor.MENSAJE_TEXTO_GUARDADO) == 1

    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="sí")
    assert fila["fase"] == motor.FASE_RECOGIENDO
    declarado = valores(fila)
    assert declarado["ciudad"] == "Cali"
    assert declarado["barrio"] == "San Antonio"
    assert "Local destruido" in declarado["afectaciones"]
    # Ya no vuelve a preguntar lo que la persona contó.
    assert fila["pregunta"]["campo"] == "nombre"


def test_sin_modelo_un_parrafo_llena_lo_que_reconoce_y_pide_solo_lo_que_falta(doble, sesion):
    con_ia()
    cid = abrir_con_ia(sesion, None)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto=PARRAFO)
    declarado = valores(fila)
    assert declarado["ciudad"] == "Cali"
    assert declarado["barrio"] == "San Antonio"
    assert fila["pregunta"]["campo"] in ("nombre", "nombre_negocio")


def test_el_barrio_se_elige_con_el_numero_de_la_lista(doble, sesion):
    con_ia()
    cid = abrir_con_ia(sesion, None)
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Ana Ficticia")
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Tienda La Esquina")
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Cali")
    assert fila["pregunta"]["campo"] == "barrio"
    assert "1. San Antonio" in preguntas(fila)[-1] and "2. Granada" in preguntas(fila)[-1]
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="2")
    assert valores(fila)["barrio"] == "Granada"


def test_el_barrio_repetido_avisa_que_elija_el_mas_cercano(doble, sesion):
    con_ia()
    cid = abrir_con_ia(sesion, None)
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Ana Ficticia")
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Tienda La Esquina")
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Cali")
    contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Las Américas")
    fila = contrato.procesar_mensaje(sesion, conversacion_id=cid, texto="Vivo cerca al parque")
    assert fila["pregunta"]["campo"] == "barrio"
    assert "elija el más cercano" in preguntas(fila)[-1]
