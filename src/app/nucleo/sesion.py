"""Sesión de la petición: de dónde salen los claims.

La autenticación real (cookies de sesión, roles, organizaciones) la entrega el
módulo identidad en el issue 03. Mientras tanto existe una sesión SIMULADA, solo
para datos ficticios: los claims llegan en tres cabeceras.

    X-Traza-Usuario       uuid del usuario
    X-Traza-Organizacion  uuid de la organización
    X-Traza-Rol           entidad | entregador | comerciante | admin

Se activa con `seguridad.sesion_simulada` y el arranque la rechaza cuando el
backend es PostgreSQL en producción. Sin ella, o sin las cabeceras, la respuesta
es 401: sin claims no se ve nada.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, Request

from . import configuracion
from .claims import Claims

CABECERA_USUARIO = "x-traza-usuario"
CABECERA_ORGANIZACION = "x-traza-organizacion"
CABECERA_ROL = "x-traza-rol"


def claims_actuales(request: Request) -> Claims:
    """Dependencia de FastAPI: los claims de quien hace la petición."""
    if not configuracion.sesion_simulada():
        raise HTTPException(
            status_code=401,
            detail="No hay sesión: la autenticación real la entrega el módulo identidad.",
        )
    cabeceras = request.headers
    try:
        usuario = cabeceras.get(CABECERA_USUARIO)
        organizacion = cabeceras.get(CABECERA_ORGANIZACION)
        claims = Claims(
            usuario_id=UUID(usuario) if usuario else None,
            organizacion_id=UUID(organizacion) if organizacion else None,
            rol=cabeceras.get(CABECERA_ROL) or None,
        )
    except ValueError:
        raise HTTPException(status_code=401, detail="Cabeceras de sesión simulada inválidas.") from None
    if not claims.autenticado:
        raise HTTPException(status_code=401, detail="Falta la sesión simulada (cabecera X-Traza-Rol).")
    return claims
