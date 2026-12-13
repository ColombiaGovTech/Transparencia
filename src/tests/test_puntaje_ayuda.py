"""Ayudas de las pruebas del puntaje: escenarios con datos ficticios sobre la semilla. No contiene pruebas.

El programa "a3" es el Mercado solidario de la Alcaldía (kit de alimentos, del 2026-11-01 al 2027-02-28).
Quien no tiene nada de alimentos en la semilla y sirve de lienzo en blanco es "z4-03".
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

import pytest

from app.modulos.entregas import contrato as entregas
from app.modulos.identidad import contrato as identidad
from app.modulos.puntaje import contrato as puntaje
from app.modulos.puntaje import parametros
from app.nucleo.datos.protocolo import Fila, Sesion

KIT_ALIMENTOS = "kit de alimentos"
KIT_RECUPERACION = "kit de recuperación"
ZONA = "CALI-003"
EN_BLANCO = "z4-03"
ZONA_EN_BLANCO = "CALI-004"  # el único negocio de z4-03 está aquí: solo con una jornada en su zona se le puede incluir


@pytest.fixture(autouse=True)
def parametros_iniciales():
    """Los parámetros del puntaje son del proceso: cada prueba arranca y termina con los iniciales."""
    parametros.restablecer()
    yield
    parametros.restablecer()


def registrar_ayuda(
    s: Sesion, ids, persona: str, *, fecha: str | None, certeza: float, tipo: str = KIT_ALIMENTOS,
    estado_entrega: str | None = "entregado", archivo: str = "prueba_ficticia.csv", vinculada: bool = True,
) -> Fila:
    """Un registro de ayuda de la entidad: vinculado a la persona, o suelto con su mismo documento."""
    valores = {"ciudad": "Cali", "tipo_apoyo": tipo, "fecha": fecha, "estado_entrega": estado_entrega,
               "archivo_origen": archivo, "certeza": certeza}
    if vinculada:
        valores["beneficiario_id"] = ids.b(persona)
    else:
        b = identidad.obtener_beneficiario(s, ids.b(persona))
        valores.update(seudonimo_documento=b["seudonimo_documento"], version_llave=b["version_llave"])
    return s.repo("ingesta").insertar("registro_ayuda", valores)


def nueva_jornada(
    s: Sesion, ids, programa: str, fecha: date, nombre: str = "Jornada de prueba (FICTICIO)", zona: str = ZONA
) -> Fila:
    return entregas.crear_jornada(s, programa_id=UUID(ids.programa(programa)), zona_codigo=zona, nombre=nombre, fecha=fecha)


def poner_entrega(s: Sesion, jornada: Fila, ids, persona: str, estado: str) -> Fila:
    """Una entrega en el estado dado, sin pasar por el recorrido (para armar el escenario)."""
    return s.repo("entregas").insertar(
        "entrega", {"jornada_id": jornada["id"], "beneficiario_id": ids.b(persona), "estado": estado}
    )


def nuevo_programa(s: Sesion, *, tipo: str, inicio: str, fin: str, nombre: str = "Programa de prueba (FICTICIO)") -> Fila:
    return s.repo("entregas").insertar(
        "programa", {"nombre": nombre, "tipo_apoyo": tipo, "periodo_inicio": inicio, "periodo_fin": fin}
    )


def puntaje_de(s: Sesion, ids, persona: str, programa: str = "a3", tipo: str = KIT_ALIMENTOS) -> Fila:
    fila = puntaje.puntaje_de(s, UUID(ids.b(persona)), tipo, UUID(ids.programa(programa)))
    assert fila is not None
    return fila


def valor(s: Sesion, ids, persona: str, programa: str = "a3", tipo: str = KIT_ALIMENTOS) -> float:
    return puntaje_de(s, ids, persona, programa, tipo)["probabilidad"]
