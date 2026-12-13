"""Rutas de lectura de las tablas de un módulo, para arrancar con datos ya.

Cada módulo monta con esto sus GET sobre sus propias tablas. Salen sin las
columnas sensibles (seudónimo, versión de llave, contacto cifrado) y con los
claims de la sesión: la base, o su emulación en el backend JSON, decide qué ve
cada quien. Cuando un módulo necesite más, escribe sus rutas y deja esto atrás.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from . import datos
from .claims import Claims
from .datos import esquema
from .datos.esquema import Tabla
from .datos.protocolo import Conflicto, NoEncontrado, Prohibido, RegistroAnulado, ValorInvalido
from .sesion import claims_actuales


@contextmanager
def errores_http() -> Iterator[None]:
    """Traduce los errores de la capa de datos a la respuesta HTTP que les corresponde.

    Lo usan las rutas que llaman a una función de contrato: no existe o no se ve es 404
    (para la sesión es lo mismo), prohibido es 403, un valor inválido 422 y un choque con
    el estado actual 409.
    """
    try:
        yield
    except NoEncontrado:
        raise HTTPException(status_code=404, detail="No encontrado.") from None
    except Prohibido as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    except (Conflicto, RegistroAnulado) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except ValueError as exc:  # incluye ValorInvalido
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _listado(modulo: str, t: Tabla) -> Callable[..., dict[str, Any]]:
    def listar(incluir_anuladas: bool = False, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
        with datos.sesion(claims) as s:
            filas = s.repo(modulo).listar(t.nombre, incluir_anuladas=incluir_anuladas)
        return {"datos": [esquema.proyectar(t, f) for f in filas], "total": len(filas)}

    return listar


def _uno(modulo: str, t: Tabla) -> Callable[..., dict[str, Any]]:
    def obtener(id: str, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
        try:
            with datos.sesion(claims) as s:
                fila = s.repo(modulo).obtener(t.nombre, id)
        except ValorInvalido:
            fila = None
        if fila is None:
            raise HTTPException(status_code=404, detail="No encontrado.")
        return esquema.proyectar(t, fila)

    return obtener


def router_de_lectura(modulo: str, recursos: dict[str, str]) -> APIRouter:
    """`recursos` mapea el segmento de la ruta a la tabla: {"beneficiarios": "beneficiario"}."""
    router = APIRouter(tags=[modulo])
    for segmento, nombre_tabla in recursos.items():
        t = esquema.tabla(nombre_tabla)
        router.add_api_route(f"/{segmento}", _listado(modulo, t), methods=["GET"], name=f"listar_{nombre_tabla}")
        router.add_api_route(f"/{segmento}/{{id}}", _uno(modulo, t), methods=["GET"], name=f"obtener_{nombre_tabla}")
    return router
