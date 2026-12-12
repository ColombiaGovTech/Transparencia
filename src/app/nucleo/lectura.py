"""Rutas de lectura de las tablas de un módulo, para arrancar con datos ya.

Cada módulo monta con esto sus GET sobre sus propias tablas. Salen sin las
columnas sensibles (seudónimo, versión de llave, contacto cifrado) y con los
claims de la sesión: la base, o su emulación en el backend JSON, decide qué ve
cada quien. Cuando un módulo necesite más, escribe sus rutas y deja esto atrás.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from . import datos
from .claims import Claims
from .datos import esquema
from .datos.protocolo import ValorInvalido
from .sesion import claims_actuales


def router_de_lectura(modulo: str, recursos: dict[str, str]) -> APIRouter:
    """`recursos` mapea el segmento de la ruta a la tabla: {"beneficiarios": "beneficiario"}."""
    router = APIRouter(tags=[modulo])

    for segmento, nombre_tabla in recursos.items():
        t = esquema.tabla(nombre_tabla)

        def listar(
            incluir_anuladas: bool = False, claims: Claims = Depends(claims_actuales), _t=t
        ) -> dict[str, Any]:
            with datos.sesion(claims) as s:
                filas = s.repo(modulo).listar(_t.nombre, incluir_anuladas=incluir_anuladas)
            return {"datos": [esquema.proyectar(_t, f) for f in filas], "total": len(filas)}

        def uno(id: str, claims: Claims = Depends(claims_actuales), _t=t) -> dict[str, Any]:
            try:
                with datos.sesion(claims) as s:
                    fila = s.repo(modulo).obtener(_t.nombre, id)
            except ValorInvalido:
                raise HTTPException(status_code=404, detail="No encontrado.") from None
            if fila is None:
                raise HTTPException(status_code=404, detail="No encontrado.")
            return esquema.proyectar(_t, fila)

        router.add_api_route(f"/{segmento}", listar, methods=["GET"], name=f"listar_{nombre_tabla}")
        router.add_api_route(f"/{segmento}/{{id}}", uno, methods=["GET"], name=f"obtener_{nombre_tabla}")
    return router
