"""Rutas del módulo identidad: lectura de sus tablas e inicio y cierre de sesión.

    POST /api/identidad/sesion          inicia sesión (JSON: tipo, identificador, clave)
    GET  /api/identidad/sesion          la sesión actual (para recargar la interfaz)
    POST /api/identidad/sesion/cerrar   cierra la sesión en el servidor (exige CSRF)
    POST /api/identidad/enlace          usa un enlace de un solo uso (JSON: enlace) y abre sesión
    POST /api/identidad/clave           crea la clave del comerciante que entró por enlace (CSRF)
    POST /api/identidad/tomas           una entidad toma un registro ciudadano (beneficiario_id, motivo)
    POST /api/identidad/tomas/{id}/anulacion   la entidad deja de verlo (motivo); nada se borra
    POST /api/identidad/concesiones     el admin concede a otra entidad leer su padrón (organizacion_receptora_id, dias)
    POST /api/identidad/concesiones/{id}/anulacion   el admin la anula (motivo); nada se borra
    GET  /api/identidad/concesiones     las que dio y las que recibió (solo admin)
    GET  /api/identidad/receptoras-de-concesion   a quién puede concederle (id, nombre y tipo; solo admin)

El enlace se consume solo con POST. Un GET a /api/identidad/enlace responde 405 y
no lo gasta: la vista previa de WhatsApp abre los enlaces que recibe.

Las pantallas de ingreso las escribe cada área; estas rutas y sus reglas son de
este módulo. La lógica de cookies, CSRF y bloqueo vive en `nucleo.sesion`.
"""

from typing import Any, Literal
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from starlette.concurrency import run_in_threadpool

from ...nucleo import credenciales, datos, limite
from ...nucleo import sesion as sesion_nucleo
from ...nucleo.claims import Claims
from ...nucleo.datos import esquema
from ...nucleo.lectura import errores_http, router_de_lectura
from ...nucleo.sesion import SesionIniciada, claims_actuales, sesion_actual
from . import contrato

router = router_de_lectura(
    "identidad",
    {
        "organizaciones": "organizacion",
        "usuarios": "usuario_organizacion",
        "entregadores": "entregador",
        "beneficiarios": "beneficiario",
        "tomas": "toma_registro",
        "concesiones": "concesion",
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

@router.get("/beneficiarios/{beneficiario_id}/qr")
def qr_del_beneficiario(beneficiario_id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """QR vigente del beneficiario. SIMULADO (issue 24): el código lleva el identificador adentro."""
    with errores_http(), datos.sesion(claims) as s:
        codigo = contrato.qr_vigente(s, beneficiario_id)
    return {"beneficiario_id": str(beneficiario_id), "codigo": codigo, "vigente": codigo is not None, "simulado": True}


@router.post("/beneficiarios/{id}/qr", status_code=201)
def emitir_qr(id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Emite un QR nuevo e invalida el vigente. Lo pide la entidad o el propio comerciante. SIMULADO (issue 24)."""
    with errores_http(), datos.sesion(claims) as s:
        codigo = contrato.emitir_qr(s, id)
    return {"beneficiario_id": str(id), "codigo": codigo, "vigente": True, "simulado": True}


@router.get("/qr/{codigo}")
def resolver_qr(codigo: str, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Beneficiario de un QR vigente, como lo haría el entregador al escanear."""
    with errores_http(), datos.sesion(claims) as s:
        beneficiario = contrato.resolver_qr(s, codigo)
    if beneficiario is None:
        raise HTTPException(status_code=404, detail="QR inexistente o revocado.")
    return {"beneficiario_id": str(beneficiario), "simulado": True}


class TomaEntrada(BaseModel):
    beneficiario_id: UUID
    motivo: str = Field(min_length=1, max_length=500)


class AnulacionEntrada(BaseModel):
    motivo: str = Field(min_length=1, max_length=500)


@router.post("/tomas", status_code=201)
def tomar_registro(entrada: TomaEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Una entidad toma un registro ciudadano para verlo completo. SIMULADO (issue 12).

    Responde 404 si el registro no existe o no es ciudadano, 403 si la sesión no es de una entidad
    y 409 si la entidad ya lo tiene tomado. Deja quién, cuándo y por qué.
    """
    with errores_http(), datos.sesion(claims) as s:
        toma = contrato.tomar_registro(s, entrada.beneficiario_id, entrada.motivo)
    return {**esquema.proyectar("toma_registro", toma), "simulado": True}


@router.post("/tomas/{id}/anulacion")
def anular_toma(id: UUID, entrada: AnulacionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Anula una toma: la entidad deja de ver el registro. Nada se borra. SIMULADO (issue 12)."""
    with errores_http(), datos.sesion(claims) as s:
        toma = contrato.anular_toma(s, id, entrada.motivo)
    return {**esquema.proyectar("toma_registro", toma), "simulado": True}


class ConcesionEntrada(BaseModel):
    organizacion_receptora_id: UUID
    dias: int | None = Field(default=None, ge=1, le=365, description="Vigencia; sin ella, la configurada (30 días).")


@router.post("/concesiones", status_code=201)
def conceder_lectura(entrada: ConcesionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """El administrador concede a otra entidad la lectura de los datos personales de su padrón (CA-26).

    Vence siempre. Responde 403 si quien llama no es administrador, 422 si la receptora es la propia
    organización, y 409 si la receptora no existe o ya hay una vigente a esa entidad (se anula antes).
    """
    with errores_http(), datos.sesion(claims) as s:
        concesion = contrato.conceder_lectura(
            s, organizacion_receptora_id=entrada.organizacion_receptora_id, dias=entrada.dias)
    return esquema.proyectar("concesion", concesion)


@router.post("/concesiones/{id}/anulacion")
def anular_concesion(id: UUID, entrada: AnulacionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Anula una concesión: la receptora deja de leer en la siguiente petición. Nada se borra.

    Responde 404 a quien no ve la concesión, 403 al administrador de la receptora y 409 si ya estaba anulada.
    """
    with errores_http(), datos.sesion(claims) as s:
        concesion = contrato.anular_concesion(s, id, entrada.motivo)
    return esquema.proyectar("concesion", concesion)


@router.get("/receptoras-de-concesion")
def receptoras_de_concesion(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """A quién puede concederle el administrador: id, nombre y tipo de las demás organizaciones vigentes."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.listar_organizaciones_receptoras(s)
    return {"datos": filas, "total": len(filas)}


@router.get("/usuarios/{usuario_id}/rol")
def rol_del_usuario(usuario_id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Rol del usuario en la organización de la sesión."""
    if claims.organizacion_id is None:
        raise HTTPException(status_code=401, detail="La sesión no tiene organización.")
    with errores_http(), datos.sesion(claims) as s:
        rol = contrato.rol_en_organizacion(s, usuario_id, claims.organizacion_id)
    if rol is None:
        raise HTTPException(status_code=404, detail="No encontrado.")
    return {"usuario_id": str(usuario_id), "organizacion_id": str(claims.organizacion_id), "rol": rol}
