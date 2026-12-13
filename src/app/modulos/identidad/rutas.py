"""Rutas del módulo identidad: lectura de sus tablas e inicio y cierre de sesión.

    POST /api/identidad/sesion          inicia sesión (JSON: tipo, identificador, clave)
    GET  /api/identidad/sesion          la sesión actual (para recargar la interfaz)
    POST /api/identidad/sesion/cerrar   cierra la sesión en el servidor (exige CSRF)
    POST /api/identidad/enlace          usa un enlace de un solo uso (JSON: enlace) y abre sesión
    POST /api/identidad/clave           crea la clave del comerciante que entró por enlace (CSRF)

El enlace se consume solo con POST. Un GET a /api/identidad/enlace responde 405 y
no lo gasta: la vista previa de WhatsApp abre los enlaces que recibe.

Las pantallas de ingreso las escribe cada área; estas rutas y sus reglas son de
este módulo. La lógica de cookies, CSRF y bloqueo vive en `nucleo.sesion`.
"""

from typing import Literal

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from starlette.concurrency import run_in_threadpool

from ...nucleo import credenciales, limite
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


class UsoDeEnlace(BaseModel):
    """El valor del enlace que la interfaz tomó del fragmento de su URL."""

    enlace: str = Field(min_length=1, max_length=100)


class ClaveNueva(BaseModel):
    """Clave de seis dígitos, sin dígitos iguales ni seguidos."""

    clave: str = Field(min_length=1, max_length=32)


def _rechazar_otro_sitio(request: Request) -> None:
    """Inicio de sesión y uso de enlace solo desde la interfaz.

    `Sec-Fetch-Site: cross-site` no basta: otro subdominio de arkoiot.com es el mismo
    sitio y podría hacer que el navegador de alguien use un enlace ajeno. Si llega
    `Origin`, debe ser uno de `cors.allowedOrigins`.
    """
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(status_code=403, detail="Inicio de sesión desde otro sitio.", headers=_SIN_CACHE)
    if not sesion_nucleo.origen_permitido(request):
        raise HTTPException(status_code=403, detail="Inicio de sesión desde un origen no autorizado.", headers=_SIN_CACHE)


@router.post("/sesion")
async def iniciar_sesion(ingreso: Ingreso, request: Request, response: Response) -> dict[str, object]:
    # Un sitio ajeno no puede iniciar sesión por la persona (CSRF de ingreso): el
    # cuerpo es JSON, que un formulario de otro sitio no puede enviar, y además se
    # rechaza lo que el navegador marca como de otro sitio. hackathon.arkoiot.com y
    # api.arkoiot.com son el mismo sitio ("same-site"). Staging en *.pages.dev sí es
    # otro sitio: allí este inicio responde 403 y se usa la sesión simulada hasta que
    # staging tenga un dominio bajo arkoiot.com (ADR 0012).
    _rechazar_otro_sitio(request)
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


@router.post("/enlace")
async def usar_enlace(uso: UsoDeEnlace, request: Request, response: Response) -> dict[str, object]:
    """Consume el enlace y deja la cookie de sesión. Mismas defensas que el inicio de sesión."""
    _rechazar_otro_sitio(request)
    try:
        sesion, valor_cookie = await run_in_threadpool(
            sesion_nucleo.consumir_enlace, uso.enlace, ip=limite.ip_cliente(request)
        )
    except sesion_nucleo.EnlaceInvalido as exc:
        raise HTTPException(status_code=401, detail=str(exc), headers=_SIN_CACHE) from None
    except sesion_nucleo.DemasiadosIntentos as exc:
        raise HTTPException(status_code=429, detail=str(exc),
                            headers={**_SIN_CACHE, "retry-after": str(exc.segundos)}) from None
    response.headers["cache-control"] = "no-store"
    sesion_nucleo.poner_cookies(response, sesion, valor_cookie)
    return sesion.publica()


@router.post("/clave", status_code=204)
async def crear_clave(
    nueva: ClaveNueva, request: Request, response: Response, sesion: SesionIniciada = Depends(sesion_actual),
) -> None:
    """Crea la clave de la cuenta de esta sesión si aún no tiene. Exige el token CSRF."""
    try:
        await sesion_nucleo.crear_clave_async(request, sesion, nueva.clave)
    except credenciales.ClaveInvalida as exc:
        raise HTTPException(status_code=422, detail=str(exc), headers=_SIN_CACHE) from None
    except sesion_nucleo.ClaveYaCreada as exc:
        raise HTTPException(status_code=409, detail=str(exc), headers=_SIN_CACHE) from None
    except sesion_nucleo.ClaveEnCurso as exc:
        raise HTTPException(status_code=429, detail=str(exc), headers={**_SIN_CACHE, "retry-after": "2"}) from None
    except sesion_nucleo.Ocupado as exc:
        raise HTTPException(status_code=503, detail=str(exc), headers={**_SIN_CACHE, "retry-after": "5"}) from None
    response.headers["cache-control"] = "no-store"


@router.get("/sesion")
def consultar_sesion(sesion: SesionIniciada = Depends(sesion_actual)) -> dict[str, object]:
    return sesion.publica()


@router.post("/sesion/cerrar", status_code=204)
def cerrar_sesion(request: Request, response: Response, _: SesionIniciada = Depends(sesion_actual)) -> None:
    sesion_nucleo.cerrar(request)
    sesion_nucleo.quitar_cookies(response)
    response.headers["cache-control"] = "no-store"
