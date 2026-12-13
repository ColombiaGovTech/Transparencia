"""Rutas HTTP del módulo registro (issues [05] #13 y [06] #23).

Conserva las rutas de lectura (`GET /api/registro/negocios` y `/{id}`) y expone
el flujo web sin JavaScript bajo `/api/registro/web*`. Además, el registro propio del
comerciante en JSON (`POST /api/registro/registros`, para el chat y la interfaz) y dos
lecturas simuladas, mientras los issues dueños las reemplazan.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from urllib.parse import parse_qs

from typing import Any
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ...nucleo import datos, limite
from ...nucleo.claims import ROL_COMERCIANTE, Claims
from ...nucleo.datos import esquema
from ...nucleo.datos.protocolo import Sesion
from ...nucleo.lectura import errores_http, router_de_lectura
from ...nucleo.sesion import claims_actuales
from . import contrato, html, imagen_qr, motor, seguridad

router = router_de_lectura("registro", {"negocios": "negocio"})

COOKIE_SESION_INICIAL = "traza_registro_sesion"


@dataclass
class ContextoWeb:
    """Dependencias configurables del flujo web (permite pruebas aisladas sin tocar otros carriles)."""

    limitador: seguridad.LimitadorFrecuencia
    idempotencia: motor.RegistroIdempotencia
    adaptadores: motor.AdaptadoresRegistro
    abrir_sesion: Callable[[Request], AbstractContextManager[Sesion]]


def _abrir_sesion_por_defecto(request: Request) -> AbstractContextManager[Sesion]:
    """Abre sesión de datos con claims del entorno o sesión simulada si viene en cabeceras."""
    from uuid import UUID

    cab = request.headers
    try:
        u = cab.get("x-traza-usuario")
        o = cab.get("x-traza-organizacion")
        r = cab.get("x-traza-rol")
        claims = Claims(
            usuario_id=UUID(u) if u else None,
            organizacion_id=UUID(o) if o else None,
            rol=r or None,
        )
    except ValueError:
        claims = Claims()
    return datos.sesion(claims)


_contexto_web = ContextoWeb(
    limitador=seguridad.LimitadorFrecuencia(limite=20, ventana_segundos=60),
    idempotencia=motor.IDEMPOTENCIA_DEFECTO,
    adaptadores=motor.AdaptadoresRegistro(),
    abrir_sesion=_abrir_sesion_por_defecto,
)


def obtener_contexto_web() -> ContextoWeb:
    return _contexto_web


async def _leer_formulario(request: Request) -> dict[str, list[str]]:
    """Parsea `application/x-www-form-urlencoded` con la biblioteca estándar (sin python-multipart)."""
    cuerpo = (await request.body()).decode("utf-8", errors="replace")
    return parse_qs(cuerpo, keep_blank_values=True)


def _uno(campos: dict[str, list[str]], nombre: str) -> str:
    lista = campos.get(nombre)
    return lista[0] if lista else ""


def _varios(campos: dict[str, list[str]], nombre: str) -> tuple[str, ...]:
    return tuple(v for v in campos.get(nombre, []) if v)


def _valores_vista(campos: dict[str, list[str]]) -> dict[str, object]:
    """Conserva lo escrito por el usuario excepto la clave y su confirmación."""
    return {
        "nombre": _uno(campos, "nombre"),
        "nombre_negocio": _uno(campos, "nombre_negocio"),
        "ciudad": _uno(campos, "ciudad"),
        "barrio": _uno(campos, "barrio"),
        "direccion": _uno(campos, "direccion"),
        "afectaciones": list(_varios(campos, "afectaciones")),
        "necesidades": list(_varios(campos, "necesidades")),
        "detalle_libre": _uno(campos, "detalle_libre"),
        "telefono": _uno(campos, "telefono"),
        "tipo_documento": _uno(campos, "tipo_documento"),
        "numero_documento": _uno(campos, "numero_documento"),
    }


def _borrador_desde_campos(campos: dict[str, list[str]], *, clave_hash: str | None = None) -> motor.BorradorRegistro:
    return motor.BorradorRegistro(
        nombre=_uno(campos, "nombre"),
        nombre_negocio=_uno(campos, "nombre_negocio"),
        ciudad=_uno(campos, "ciudad"),
        barrio=_uno(campos, "barrio"),
        direccion=_uno(campos, "direccion"),
        afectaciones=_varios(campos, "afectaciones"),
        telefono=_uno(campos, "telefono"),
        clave=_uno(campos, "clave"),
        clave_confirmacion=_uno(campos, "clave_confirmacion"),
        necesidades=_varios(campos, "necesidades"),
        detalle_libre=_uno(campos, "detalle_libre"),
        tipo_documento=_uno(campos, "tipo_documento"),
        numero_documento=_uno(campos, "numero_documento"),
        acepta_tratamiento=_uno(campos, "acepta_tratamiento") in ("1", "true", "on", "si"),
        clave_idempotencia=_uno(campos, "clave_idempotencia"),
        clave_hash_precalculada=clave_hash,
    )


def _origen_ip(request: Request) -> str:
    reenviado = request.headers.get("x-forwarded-for")
    if reenviado:
        return reenviado.split(",")[0].strip()
    return request.client.host if request.client else "desconocido"


def _respuesta_html(contenido: str, *, status_code: int = 200, headers: dict[str, str] | None = None) -> HTMLResponse:
    cabeceras = {"Cache-Control": "no-store"}
    if headers:
        cabeceras.update(headers)
    return HTMLResponse(content=contenido, status_code=status_code, headers=cabeceras)


def _verificar_seguridad_post(request: Request, campos: dict[str, list[str]]) -> HTMLResponse | None:
    if not seguridad.validar_token_csrf(_uno(campos, "csrf_token")):
        return _respuesta_html(
            html.render_formulario(
                _valores_vista(campos),
                {},
                seguridad.generar_token_csrf(),
                mensaje_general="Solicitud rechazada: token de seguridad inválido o expirado.",
                pedir_clave_de_nuevo=True,
            ),
            status_code=403,
        )
    permitido, espera = _contexto_web.limitador.verificar(_origen_ip(request))
    if not permitido:
        return _respuesta_html(
            html.render_formulario(
                _valores_vista(campos),
                {},
                seguridad.generar_token_csrf(),
                mensaje_general="Demasiados envíos seguidos. Espere unos segundos e intente de nuevo.",
                pedir_clave_de_nuevo=True,
            ),
            status_code=429,
            headers={"Retry-After": str(espera)},
        )
    return None


@router.get("/web", response_class=HTMLResponse, name="formulario_registro_web", include_in_schema=False)
@router.get("/web/formulario", response_class=HTMLResponse, name="formulario_registro_web_alias", include_in_schema=False)
def ver_formulario() -> HTMLResponse:
    """Formulario web inicial sin JavaScript (CA-1, CA-17)."""
    token = seguridad.generar_token_csrf()
    return _respuesta_html(html.render_formulario({}, {}, token))


@router.post("/web/resumen", response_class=HTMLResponse, name="resumen_registro_web", include_in_schema=False)
async def revisar_resumen(request: Request) -> HTMLResponse:
    """Valida los campos y muestra el resumen confirmable sin guardar nada aún (CA-2, CA-6, CA-7)."""
    campos = await _leer_formulario(request)
    bloqueo = _verificar_seguridad_post(request, campos)
    if bloqueo is not None:
        return bloqueo

    borrador = _borrador_desde_campos(campos)
    validacion = motor.validar_borrador(borrador)
    token = seguridad.generar_token_csrf()
    if not validacion.valido or validacion.datos is None:
        return _respuesta_html(
            html.render_formulario(
                _valores_vista(campos),
                validacion.errores,
                token,
                pedir_clave_de_nuevo=True,
            ),
            status_code=400,
        )

    clave_idem = secrets.token_hex(16)
    clave_sellada = seguridad.sellar_clave_hash(validacion.datos.clave_hash, clave_idem)
    return _respuesta_html(html.render_resumen(validacion.datos, clave_sellada, clave_idem, token))


@router.post("/web/corregir", response_class=HTMLResponse, name="corregir_registro_web", include_in_schema=False)
async def corregir_formulario(request: Request) -> HTMLResponse:
    """Devuelve al formulario conservando lo escrito y pidiendo de nuevo la clave (CA-3)."""
    campos = await _leer_formulario(request)
    bloqueo = _verificar_seguridad_post(request, campos)
    if bloqueo is not None:
        return bloqueo
    token = seguridad.generar_token_csrf()
    return _respuesta_html(
        html.render_formulario(_valores_vista(campos), {}, token, pedir_clave_de_nuevo=True)
    )


@router.post("/web/confirmar", response_class=HTMLResponse, name="confirmar_registro_web", include_in_schema=False)
async def confirmar_web(request: Request) -> HTMLResponse:
    """Revalida datos, exige aviso aceptado y crea el registro en una sola transacción (CA-4..CA-8)."""
    campos = await _leer_formulario(request)
    bloqueo = _verificar_seguridad_post(request, campos)
    if bloqueo is not None:
        return bloqueo

    token = seguridad.generar_token_csrf()
    clave_idem = _uno(campos, "clave_idempotencia")
    clave_sellada = _uno(campos, "clave_sellada")
    clave_hash = seguridad.abrir_clave_sellada(clave_sellada, clave_idem)
    if clave_hash is None:
        return _respuesta_html(
            html.render_formulario(
                _valores_vista(campos),
                {"clave": "Por seguridad, ingrese nuevamente su clave de 6 dígitos."},
                token,
                pedir_clave_de_nuevo=True,
            ),
            status_code=400,
        )

    borrador = _borrador_desde_campos(campos, clave_hash=clave_hash)
    validacion_previa = motor.validar_borrador(borrador)
    if not validacion_previa.valido or validacion_previa.datos is None:
        # CL-2: datos alterados desde el resumen -> se rechazan y se muestran junto al campo.
        return _respuesta_html(
            html.render_formulario(
                _valores_vista(campos),
                validacion_previa.errores,
                token,
                pedir_clave_de_nuevo=True,
            ),
            status_code=400,
        )

    if not borrador.acepta_tratamiento:
        # CA-5: falta aceptar el aviso -> permanece en el resumen y no guarda nada.
        return _respuesta_html(
            html.render_resumen(
                validacion_previa.datos,
                clave_sellada,
                clave_idem,
                token,
                error_aviso="Debe aceptar el aviso de tratamiento de datos para confirmar.",
            ),
            status_code=400,
        )

    try:
        with _contexto_web.abrir_sesion(request) as sesion:
            resultado, errores = motor.confirmar_registro(
                sesion,
                borrador,
                adaptadores=_contexto_web.adaptadores,
                idempotencia=_contexto_web.idempotencia,
            )
    except motor.ErrorPersistenciaRegistro as exc:
        # CL-8: fallo de persistencia -> 503 conservando respuestas menos la clave.
        return _respuesta_html(
            html.render_formulario(
                _valores_vista(campos),
                {},
                token,
                mensaje_general=str(exc),
                pedir_clave_de_nuevo=True,
            ),
            status_code=503,
        )

    if errores or resultado is None:
        return _respuesta_html(
            html.render_formulario(
                _valores_vista(campos),
                errores,
                token,
                pedir_clave_de_nuevo=True,
            ),
            status_code=400,
        )

    if resultado.estado == "documento_existente":
        # CA-15: respuesta fija sin revelar datos del registro existente.
        return _respuesta_html(html.render_documento_existente(resultado.mensaje), status_code=409)

    respuesta = _respuesta_html(html.render_perfil(resultado), status_code=200)
    if resultado.beneficiario_id:
        respuesta.set_cookie(
            key=COOKIE_SESION_INICIAL,
            value=seguridad.firmar_sesion_inicial(resultado.beneficiario_id),
            httponly=True,
            samesite="lax",
            path="/api/registro",
        )
    return respuesta


# ------------------------------------------------------------------ registro propio en JSON (SIMULADO)

@router.get("/negocios/de-beneficiario/{beneficiario_id}")
def negocios_de(beneficiario_id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Negocios vigentes de un beneficiario."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.listar_negocios(s, beneficiario_id)
    return {"datos": [esquema.proyectar("negocio", f) for f in filas], "total": len(filas)}


@router.get("/conteos-por-zona")
def conteos_por_zona(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Personas con negocio por zona, de la organización de la sesión."""
    with errores_http(), datos.sesion(claims) as s:
        conteos = contrato.conteos_por_zona(s)
    return {"datos": conteos, "total": len(conteos)}


class NegocioEntrada(BaseModel):
    nombre: str
    actividad: str | None = None
    ubicacion: dict[str, Any] | None = None


class RegistroEntrada(BaseModel):
    canal: str = "web"
    tipo_documento: str
    numero_documento: str
    contacto: dict[str, str]
    negocio: NegocioEntrada
    acepta_tratamiento: bool


@router.post("/registros", status_code=201)
def registrar(entrada: RegistroEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """El comerciante se registra por su cuenta (web o chat) y acepta el aviso de tratamiento de sus datos.

    Perfil y negocio quedan a su nombre en el registro ciudadano, con la zona de su ubicación.
    No devuelve el documento ni el contacto. SIMULADO (issues 13 y 23).
    """
    with errores_http(), datos.sesion(claims) as s:
        creado = contrato.registrar_comerciante(
            s, tipo_documento=entrada.tipo_documento, numero_documento=entrada.numero_documento,
            contacto=entrada.contacto, negocio=entrada.negocio.model_dump(), acepta_tratamiento=entrada.acepta_tratamiento,
            canal=entrada.canal,
        )
    return {**creado, "simulado": True}


# ------------------------------------------------------------------ QR opaco y revocable (#24)

# Valores iniciales del issue (CL-6): 20 resoluciones por minuto por sesión y 5 por IP sin sesión.
_RESOLUCION_POR_SESION = seguridad.LimitadorFrecuencia(limite=20, ventana_segundos=60)
_RESOLUCION_POR_IP = seguridad.LimitadorFrecuencia(limite=5, ventana_segundos=60)


def _demasiadas(espera: int) -> HTTPException:
    return HTTPException(status_code=429, detail="Demasiadas consultas. Intente más tarde.",
                         headers={"Retry-After": str(espera)})


@router.get("/mi-qr")
def mi_qr(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """El QR del comerciante de la sesión: `codigo` (26 caracteres) y `estado`. Con `Cache-Control: no-store`.

    Como toda lectura, a otro rol no le corresponde nada: `estado` "sin_registro" y ningún código (CA-8).
    """
    if claims.rol != ROL_COMERCIANTE:
        return {"beneficiario_id": None, "codigo": None, "estado": "sin_registro", "svg": None}
    with errores_http(), datos.sesion(claims) as s:
        respuesta = contrato.qr_del_comerciante(s)
    respuesta["svg"] = None if respuesta["codigo"] is None else imagen_qr.svg_del_codigo(respuesta["codigo"])
    return respuesta


class RevocacionQrEntrada(BaseModel):
    motivo: str = Field(min_length=1, max_length=300)


@router.post("/mi-qr/revocacion")
def revocar_mi_qr(entrada: RevocacionQrEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Revoca el QR con motivo y emite uno nuevo en la misma acción (CA-11). Sin sesión, 401."""
    with errores_http(), datos.sesion(claims) as s:
        actual = contrato.qr_del_comerciante(s)
        nuevo = contrato.revocar_qr(s, UUID(actual["beneficiario_id"]), entrada.motivo)
    return {"beneficiario_id": actual["beneficiario_id"], "codigo": nuevo, "estado": "vigente"}


class ResolucionQrEntrada(BaseModel):
    codigo: str = Field(max_length=64)


@router.post("/qr/resolucion")
async def resolver_qr(entrada: ResolucionQrEntrada, request: Request, response: Response) -> dict[str, Any]:
    """Si un código de QR está vigente, solo para el entregador autorizado; para cualquier otro, `vigente: false`.

    Un código revocado, inexistente o mal formado recibe la misma respuesta que uno sin permiso
    (CL-2). Nunca devuelve datos del beneficiario: la referencia mínima (negocio, apoyo y
    entidad) la da el escaneo de una entrega concreta (#19). Límite de frecuencia por sesión y,
    sin sesión, por IP: 429 con `Retry-After` (CL-6).
    """
    response.headers["cache-control"] = "no-store"
    try:
        claims = await claims_actuales(request, response)
    except HTTPException as exc:
        if exc.status_code == 401:
            permitido, espera = _RESOLUCION_POR_IP.verificar(limite.ip_cliente(request))
            if not permitido:
                raise _demasiadas(espera) from None
        raise
    permitido, espera = _RESOLUCION_POR_SESION.verificar(f"{claims.usuario_id}|{claims.organizacion_id}")
    if not permitido:
        raise _demasiadas(espera)
    with errores_http(), datos.sesion(claims) as s:
        beneficiario = contrato.resolver_qr(s, entrada.codigo)
    return {"vigente": beneficiario is not None}
