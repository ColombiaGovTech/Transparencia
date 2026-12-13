"""Contrato público del módulo conversacion (issue 23).

Registro del comerciante por chat, con mensajes de texto y de audio. El issue #23 lo construye:
este archivo solo reserva las firmas para que los demás carriles sepan a qué llamar. Al terminar
la conversación, el módulo crea el registro llamando a `registro.contrato.registrar_comerciante`;
no escribe ninguna tabla de otro módulo.

El texto y el audio de un comerciante traen documento, nombre y teléfono. La regla 5 de TRAZA
(ningún modelo los recibe) y la regla 4 (nada público es personal) rigen el diseño del #23.
"""

from __future__ import annotations

from uuid import UUID

from ...nucleo.datos.protocolo import Fila, Sesion

ISSUES = (23,)


def procesar_mensaje(
    sesion: Sesion,
    *,
    conversacion_id: UUID | None,
    texto: str | None = None,
    audio: bytes | None = None,
) -> Fila:
    """Recibe un mensaje del comerciante, de texto o de audio, y devuelve el estado de la conversación.

    Sin `conversacion_id` abre una conversación nueva. Lleva texto o audio, no ambos. La respuesta
    trae el identificador de la conversación, lo que el comerciante ya declaró y la siguiente
    pregunta. El registro se crea solo cuando el comerciante confirma y acepta el aviso de tratamiento.
    """
    raise NotImplementedError("lo reemplaza el issue #23")


def obtener_conversacion(sesion: Sesion, conversacion_id: UUID) -> Fila | None:
    """La conversación de la sesión con su estado y sus datos declarados, o None si no existe o no se ve."""
    raise NotImplementedError("lo reemplaza el issue #23")
