"""Rutas del módulo identidad: lectura de sus tablas e inicio y cierre de sesión.

    POST /api/identidad/sesion          inicia sesión (JSON: tipo, identificador, clave)
    GET  /api/identidad/sesion          la sesión actual (para recargar la interfaz)
    POST /api/identidad/sesion/cerrar   cierra la sesión en el servidor (exige CSRF)

Las pantallas de ingreso las escribe cada área; estas rutas y sus reglas son de
este módulo. La lógica de cookies, CSRF y bloqueo vive en `nucleo.sesion`.
"""

from typing import Literal

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ...nucleo import limite
from ...nucleo import sesion as sesion_nucleo
from ...nucleo.lectura import router_de_lectura
from ...nucleo.sesion import SesionIniciada, sesion_actual

router = router_de_lectura(
    "identidad",
    {
        "organizaciones": "organizacion",
        "usuarios": "usuario_organizacion",
        "entregadores": "entregador",
        "beneficiarios": "beneficiario",
    },
)

_SIN_CACHE = {"cache-control": "no-store"}


class Ingreso(BaseModel):
    """`telefono` y clave de seis dígitos (comerciante) o `correo` y contraseña (organización, entregador)."""

    tipo: Literal["telefono", "correo"]
    identificador: str = Field(min_length=1, max_length=254)
    clave: str = Field(min_length=1, max_length=256)


@router.post("/sesion")
async def iniciar_sesion(ingreso: Ingreso, request: Request, response: Response) -> dict[str, object]:
    # Un sitio ajeno no puede iniciar sesión por la persona (CSRF de ingreso): el
    # cuerpo es JSON, que un formulario de otro sitio no puede enviar, y además se
    # rechaza lo que el navegador marca como de otro sitio. hackathon.arkoiot.com y
    # api.arkoiot.com son el mismo sitio ("same-site"). Staging en *.pages.dev sí es
    # otro sitio: allí este inicio responde 403 y se usa la sesión simulada hasta que
    # staging tenga un dominio bajo arkoiot.com (ADR 0012).
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(status_code=403, detail="Inicio de sesión desde otro sitio.", headers=_SIN_CACHE)
    # Asíncrona: esperar el cupo de verificación o la demora no ocupa un hilo del pool.
    try:
        sesion, valor_cookie = await sesion_nucleo.iniciar_async(
            ingreso.tipo, ingreso.identificador, ingreso.clave, ip=limite.ip_cliente(request)
        )
    except sesion_nucleo.AccesoRechazado as exc:
        raise HTTPException(status_code=401, detail=str(exc), headers=_SIN_CACHE) from None
    except sesion_nucleo.DemasiadosIntentos as exc:
        raise HTTPException(status_code=429, detail=str(exc),
                            headers={**_SIN_CACHE, "retry-after": str(exc.segundos)}) from None
    except sesion_nucleo.Ocupado as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={**_SIN_CACHE, "retry-after": "5"}) from None
    response.headers["cache-control"] = "no-store"
    sesion_nucleo.poner_cookies(response, sesion, valor_cookie)
    return sesion.publica()


@router.get("/sesion")
def consultar_sesion(sesion: SesionIniciada = Depends(sesion_actual)) -> dict[str, object]:
    return sesion.publica()


@router.post("/sesion/cerrar", status_code=204)
def cerrar_sesion(request: Request, response: Response, _: SesionIniciada = Depends(sesion_actual)) -> None:
    sesion_nucleo.cerrar(request)
    sesion_nucleo.quitar_cookies(response)
    response.headers["cache-control"] = "no-store"
