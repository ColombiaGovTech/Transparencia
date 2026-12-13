"""Historial de recálculos y cola de recálculos pendientes. SIMULADO hasta que existan sus tablas.

Cada recálculo agrega una fila y nada se sobrescribe (modelo de dominio, ADR 0007 punto 5). La tabla real
(`puntaje` y sus motivos, con RLS forzado) pertenece al esquema del núcleo, que este módulo no escribe:
mientras llega, las filas viven en memoria del proceso, atadas al almacén de datos activo, de modo que un
almacén nuevo (una prueba, una recarga) arranca sin historial. Cada fila lleva su organización y quien la
lee la pide con la suya; la lectura de otra organización no encuentra nada.

Límites de la simulación, que la tabla real no tendrá: la fila se agrega al instante y no sigue la transacción
de quien la originó (si esa transacción se revierte después, la fila se queda), y se pierde al reiniciar el
proceso. Con la tabla escrita por la misma sesión, el rollback la quita y nada se pierde.

La cola guarda lo que el proceso trabajador debe recalcular cuando un evento o un cambio de parámetros
afecta a muchos beneficiarios (CL-5): la petición solo anota, el trabajador calcula.
"""

from __future__ import annotations

import copy
import threading
import weakref
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from ...nucleo import datos
from ...nucleo.datos.protocolo import Fila

# --- CONSTANTS ------------------------------------------------------------

CLASE_BENEFICIARIO = "beneficiario"
CLASE_IMPORTACION = "importacion"
CLASE_PROGRAMA = "programa"
CLASE_ENTREGA = "entrega"
CLASE_COINCIDENCIA = "coincidencia"
CLASES_DE_PENDIENTE = (CLASE_BENEFICIARIO, CLASE_IMPORTACION, CLASE_PROGRAMA, CLASE_ENTREGA, CLASE_COINCIDENCIA)
INTENTOS_MAXIMOS = 3

CAUSA_BENEFICIARIO_REGISTRADO = "beneficiario registrado"
CAUSA_IMPORTACION_GUARDADA = "importación guardada"
CAUSA_COINCIDENCIA_RESUELTA = "coincidencia resuelta"
CAUSA_CAMBIO_DE_ESTADO = "cambio de estado de una entrega"
CAUSA_CAMBIO_DE_PARAMETROS = "cambio de parámetros"
CAUSA_CAMBIO_DE_PERIODO = "cambio de periodo del programa"
CAUSA_RECALCULO_MANUAL = "recálculo manual"


# --- MODELS ---------------------------------------------------------------

# One saved calculation: the value, the evidence that counts and the one that does not, when and with what parameters.
@dataclass(frozen=True)
class Calculo:
    id: str
    organizacion_id: str
    beneficiario_id: str
    programa_id: str
    tipo_apoyo: str
    periodo_inicio: str
    periodo_fin: str
    probabilidad: float
    porcentaje: float
    motivos: list[dict[str, Any]]
    parametros: dict[str, Any]
    calculado_en: str
    causa: str

    # Independent copy as a plain row, so nobody can change what was saved.
    def a_fila(self) -> Fila:
        return copy.deepcopy(self.__dict__)


# Something the worker must recalculate: a beneficiary, the owner of a delivery or match, an import or a program.
@dataclass(frozen=True)
class Pendiente:
    organizacion_id: str
    clase: str
    referencia: str
    causa: str
    intentos: int = 0


class _Estado:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.calculos: list[Calculo] = []
        self.pendientes: dict[tuple[str, str, str], Pendiente] = {}


# --- HELPERS --------------------------------------------------------------

_estados: weakref.WeakKeyDictionary[Any, _Estado] = weakref.WeakKeyDictionary()
_candado = threading.Lock()


# State tied to the active data store: a new store starts without history and without queue.
def _estado() -> _Estado:
    almacen = datos.almacen()
    with _candado:
        if almacen not in _estados:
            _estados[almacen] = _Estado()
        return _estados[almacen]


# Same beneficiary, type of aid and period: the identity of "one score" (ADR 0007, point 1).
def _misma_clave(c: Calculo, beneficiario_id: str, tipo_apoyo: str, periodo: tuple[str, str]) -> bool:
    return (c.beneficiario_id, c.tipo_apoyo, c.periodo_inicio, c.periodo_fin) == (beneficiario_id, tipo_apoyo, *periodo)


# --- MAIN -----------------------------------------------------------------

# Builds a calculation from the row the contract returns; `tipo_apoyo` is already normalized.
def nuevo_calculo(organizacion_id: str, fila: Fila, tipo_apoyo: str, causa: str) -> Calculo:
    return Calculo(
        id=str(uuid4()),
        organizacion_id=organizacion_id,
        beneficiario_id=fila["beneficiario_id"],
        programa_id=fila["programa_id"],
        tipo_apoyo=tipo_apoyo,
        periodo_inicio=fila["periodo_inicio"],
        periodo_fin=fila["periodo_fin"],
        probabilidad=fila["probabilidad"],
        porcentaje=fila["porcentaje"],
        motivos=copy.deepcopy(fila["motivos"]),
        parametros=copy.deepcopy(fila["parametros"]),
        calculado_en=datetime.now(timezone.utc).isoformat(),
        causa=causa,
    )


# Adds a row at the end; there is no way to change or remove one.
def agregar(calculo: Calculo) -> None:
    estado = _estado()
    with estado.lock:
        estado.calculos.append(calculo)


# Rows of one organization and beneficiary, oldest first; optionally only one type of aid and period.
def calculos_de(
    organizacion_id: str, beneficiario_id: str, *, tipo_apoyo: str | None = None, periodo: tuple[str, str] | None = None
) -> list[Calculo]:
    estado = _estado()
    with estado.lock:
        propios = [c for c in estado.calculos if (c.organizacion_id, c.beneficiario_id) == (organizacion_id, beneficiario_id)]
    if tipo_apoyo is not None and periodo is not None:
        propios = [c for c in propios if _misma_clave(c, beneficiario_id, tipo_apoyo, periodo)]
    return propios


# Latest row of each beneficiary and score, across organizations; the worker uses it to find what a change affects.
def ultimos_calculos() -> list[Calculo]:
    estado = _estado()
    with estado.lock:
        ultimos: dict[tuple[str, str, str, str, str], Calculo] = {}
        for c in estado.calculos:
            ultimos[(c.organizacion_id, c.beneficiario_id, c.tipo_apoyo, c.periodo_inicio, c.periodo_fin)] = c
        return list(ultimos.values())


# Queues a recalculation; asking twice for the same thing leaves one entry. Returns True if it was new.
def encolar(pendiente: Pendiente) -> bool:
    estado = _estado()
    llave = (pendiente.organizacion_id, pendiente.clase, pendiente.referencia)
    with estado.lock:
        if llave in estado.pendientes:
            return False
        estado.pendientes[llave] = pendiente
        return True


# Takes up to `maximo` entries, oldest first, so one worker pass never runs unbounded (CL-5).
def tomar(maximo: int) -> list[Pendiente]:
    estado = _estado()
    with estado.lock:
        llaves = list(estado.pendientes)[:maximo]
        return [estado.pendientes.pop(k) for k in llaves]


# What is waiting, without taking it.
def pendientes() -> list[Pendiente]:
    estado = _estado()
    with estado.lock:
        return list(estado.pendientes.values())
