"""Eventos que recalculan el puntaje: beneficiario registrado, importación guardada, coincidencia resuelta
y cambio de estado de una entrega (ADR 0007, punto 5).

Cada manejador recibe la sesión de quien publicó el evento, dentro de su misma transacción. Si es la de una
entidad de la misma organización, el cambio que originó el evento ya es visible y se recalcula ahí mismo. Si
es la de un entregador o un comerciante, o si el evento afecta a muchos beneficiarios (una importación), solo
se anota en la cola y lo atiende el trabajador después de confirmada la transacción. Un fallo del puntaje
nunca revierte la operación que lo originó: se registra y la entrada queda en la cola para reintentarse.

Dos límites. Buscar al dueño de una coincidencia recorre los registros de ayuda de cada persona que los tiene;
pasado `trabajador.LIMITE_EN_LINEA` personas se anota en la cola para no retener la petición (CL-5). Y el
historial en memoria no es transaccional: si la transacción de quien publicó se revierte después, la fila ya
agregada se queda (PENDIENTE-REVISION: la tabla real, escrita con la misma sesión, lo resuelve).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from ...nucleo import eventos
from ...nucleo.datos.protocolo import Sesion
from . import historial, trabajador

log = logging.getLogger("traza.puntaje")


# --- HELPERS --------------------------------------------------------------

# Attends the entry now when the session is the entity's own transaction; otherwise, or on failure, queues it.
# `pesada` tells whether attending it here would hold the request too long (CL-5); then the worker does it.
def _atender_o_encolar(
    sesion: Sesion | None, pendiente: historial.Pendiente, pesada: Callable[[Sesion], bool] | None = None
) -> None:
    # 1. Only an entity session of the same organization sees the change that caused the event.
    if sesion is not None and sesion.claims.es_de_entidad and str(sesion.claims.organizacion_id) == pendiente.organizacion_id:
        try:
            if pesada is None or not pesada(sesion):
                trabajador.atender(sesion, pendiente)
                return
        except Exception:  # the operation that published the event must still go through
            log.exception(
                "Puntaje: no se pudo atender %s %s (%s); queda en la cola.", pendiente.clase, pendiente.referencia, pendiente.causa
            )
    # 2. Anyone else, or a failure, leaves the entry for the worker.
    historial.encolar(pendiente)


# --- MAIN -----------------------------------------------------------------

# A new beneficiary: one person, recalculated right away.
def al_registrar_beneficiario(evento: eventos.Evento, sesion: Sesion | None) -> None:
    assert isinstance(evento, eventos.BeneficiarioRegistrado)
    _atender_o_encolar(sesion, historial.Pendiente(
        str(evento.organizacion_id), historial.CLASE_BENEFICIARIO, str(evento.beneficiario_id),
        historial.CAUSA_BENEFICIARIO_REGISTRADO,
    ))


# A saved import can touch many people: one entry in the queue, expanded by the worker (CL-5).
def al_guardar_importacion(evento: eventos.Evento, sesion: Sesion | None) -> None:
    assert isinstance(evento, eventos.ImportacionGuardada)
    historial.encolar(historial.Pendiente(
        str(evento.organizacion_id), historial.CLASE_IMPORTACION, str(evento.importacion_id),
        historial.CAUSA_IMPORTACION_GUARDADA,
    ))


# A match confirmed or rejected by a person: the owner of that match is recalculated.
def al_resolver_coincidencia(evento: eventos.Evento, sesion: Sesion | None) -> None:
    assert isinstance(evento, eventos.CoincidenciaResuelta)
    _atender_o_encolar(sesion, historial.Pendiente(
        str(evento.organizacion_id), historial.CLASE_COINCIDENCIA, str(evento.coincidencia_id),
        historial.CAUSA_COINCIDENCIA_RESUELTA,
    ), pesada=trabajador.es_pesada_la_busqueda)


# A delivery changed state: the owner of that delivery is recalculated.
def al_cambiar_estado_de_entrega(evento: eventos.Evento, sesion: Sesion | None) -> None:
    assert isinstance(evento, eventos.EntregaCambioEstado)
    _atender_o_encolar(sesion, historial.Pendiente(
        str(evento.organizacion_id), historial.CLASE_ENTREGA, str(evento.entrega_id), historial.CAUSA_CAMBIO_DE_ESTADO,
    ))


# Subscribes the four handlers; subscribing twice does not duplicate them.
def suscribir_eventos() -> None:
    eventos.suscribir(eventos.BeneficiarioRegistrado, al_registrar_beneficiario)
    eventos.suscribir(eventos.ImportacionGuardada, al_guardar_importacion)
    eventos.suscribir(eventos.CoincidenciaResuelta, al_resolver_coincidencia)
    eventos.suscribir(eventos.EntregaCambioEstado, al_cambiar_estado_de_entrega)
