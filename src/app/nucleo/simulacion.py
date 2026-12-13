"""Apoyo de las implementaciones SIMULADAS de los contratos entre módulos.

Mientras un módulo no tiene su implementación real, su contrato devuelve datos
coherentes calculados sobre las tablas que ya existen, siempre por el repositorio
de `nucleo.datos`. El estado que hoy no tiene tabla (QR emitidos y revocados,
coincidencias rechazadas, historial de entregas, resumen de importaciones, último
corte público) vive aquí, en memoria del proceso. La vista de sistema que cruza
entidades usa `ids_de_organizaciones`: en JSON recorre la semilla y en PostgreSQL
llama a `traza.organizaciones_para_simulacion()`.

Nada de esto llega a producción: cada función simulada lleva el comentario
`# SIMULADO: lo reemplaza el issue #N` y se borra cuando el módulo dueño entrega la
real. `limpiar()` deja el estado como al arrancar; las pruebas lo llaman en cada caso.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from . import datos
from .claims import ROL_ENTIDAD, Claims
from .datos.protocolo import Prohibido, Sesion

lock = threading.RLock()

# beneficiario_id -> versión vigente del QR (sin entrada: la 1, que existe desde el registro)
qr_version: dict[str, int] = {}
# (beneficiario_id, versión) -> motivo de la revocación
qr_revocados: dict[tuple[str, int], str] = {}
# coincidencia_id -> "rechazada" (las pendientes y las confirmadas se deducen de los datos)
coincidencias_rechazadas: dict[str, dict[str, Any]] = {}
# entrega_id -> eventos de cambio de estado, del más antiguo al más reciente
historial_entregas: dict[str, list[dict[str, Any]]] = {}
# (entrega_id, clave de idempotencia) -> resultado de la primera petición
claves_idempotencia: dict[tuple[str, str], dict[str, Any]] = {}
# importacion_id -> resumen de lo leído, guardado y rechazado
importaciones: dict[str, dict[str, Any]] = {}
# último corte público válido
ultimo_corte: dict[str, Any] | None = None
# entrega_id -> aceptación pendiente del beneficiario tras escaneo válido (#25)
aceptaciones_pendientes: dict[str, dict[str, Any]] = {}
# entregador_id -> última posición reportada durante jornada activa (#21)
posiciones_entregador: dict[str, dict[str, Any]] = {}


def limpiar() -> None:
    """Devuelve el estado simulado al de un proceso recién arrancado."""
    global ultimo_corte
    with lock:
        qr_version.clear()
        qr_revocados.clear()
        coincidencias_rechazadas.clear()
        historial_entregas.clear()
        claves_idempotencia.clear()
        importaciones.clear()
        ultimo_corte = None
        aceptaciones_pendientes.clear()
        posiciones_entregador.clear()


def guardar_corte(corte: dict[str, Any] | None) -> None:
    global ultimo_corte
    with lock:
        ultimo_corte = corte


def exigir_entidad(sesion: Sesion, que: str) -> None:
    """Quien está en una entidad: entidad, administrador o consulta (leen). Lanza `Prohibido` en otro caso."""
    if not sesion.claims.es_de_entidad:
        raise Prohibido(f"{que}: solo lo hacen las entidades autorizadas.")


def exigir_operador(sesion: Sesion, que: str) -> None:
    """Quien opera una entidad: entidad o administrador. `consulta` solo lee. Para acciones que escriben."""
    if not sesion.claims.opera_su_organizacion:
        raise Prohibido(f"{que}: solo lo hacen quienes operan una entidad.")


# --------------------------------------------------------- vista de sistema

def ids_de_organizaciones(sesion: Sesion) -> list[str]:
    """Organizaciones que la simulación puede recorrer.

    En el backend JSON son todas las de la semilla. En PostgreSQL las entrega
    `traza.organizaciones_para_simulacion()`, una función con permisos propios que
    solo devuelve ids; la lectura de cada organización sigue pasando por sus claims
    y por RLS.
    """
    listar = getattr(datos.almacen(), "ids_de_organizaciones", None)
    if callable(listar):
        return list(listar())
    propia = sesion.claims.organizacion_id
    return [] if propia is None else [str(propia)]


def sesiones_por_organizacion(sesion: Sesion) -> Iterator[tuple[str, Sesion]]:
    """Una sesión de entidad por cada organización, para las funciones que cruzan entidades.

    Simula lo que en PostgreSQL hará una función con permisos propios (SECURITY DEFINER).
    Cada sesión ve únicamente su organización y lo que se lea de ella se entrega ya
    resumido: quien llama nunca devuelve estos datos tal cual. Una sesión por vez.
    """
    propia = None if sesion.claims.organizacion_id is None else str(sesion.claims.organizacion_id)
    for org in ids_de_organizaciones(sesion):
        if org == propia and sesion.claims.es_de_entidad:
            yield org, sesion
            continue
        with datos.sesion(Claims(usuario_id=None, organizacion_id=UUID(org), rol=ROL_ENTIDAD)) as s:
            yield org, s


@contextmanager
def como_entidad(sesion: Sesion) -> Iterator[Sesion]:
    """Sesión con rol de entidad para que escriba quien no puede hacerlo por política.

    Simula una función con permisos propios: el entregador cambia el estado de SUS
    entregas, y solo eso, aunque la política de la tabla no le deje escribir. Quien
    llama comprueba antes, con la sesión original, que la entrega es visible para ese
    entregador. Para una entidad devuelve la misma sesión.
    """
    c = sesion.claims
    if c.es_de_entidad or c.organizacion_id is None:
        yield sesion
        return
    with datos.sesion(Claims(usuario_id=c.usuario_id, organizacion_id=c.organizacion_id, rol=ROL_ENTIDAD)) as s:
        yield s
