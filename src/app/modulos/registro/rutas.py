"""Rutas HTTP del módulo registro (issues [05] #13 y [06] #23).

Conserva las rutas de lectura (`GET /api/registro/negocios` y `/{id}`) y expone
el flujo web sin JavaScript bajo `/api/registro/web*`. Además, el registro propio del
comerciante en JSON (`POST /api/registro/registros`, para el chat y la interfaz) y dos
lecturas simuladas, mientras los issues dueños las reemplazan.

Formulario web, quién es quién (deuda del issue #43):

- La identidad sale de `nucleo.sesion.claims_actuales`. Sin sesión, quien se registra por su cuenta
  recibe del servidor una identidad nueva de comerciante en el registro ciudadano
  (`motor.claims_de_registro_propio`); el cliente nunca dicta rol ni organización.
- El CSRF va atado a una cookie del navegador y se descartan los envíos de otro origen.
- La IP del límite de frecuencia es la de `nucleo.limite.ip_cliente`.
- Este canal es del registro por cuenta propia: con sesión de entidad, administrador o entregador, o con un
  comerciante que ya tiene registro, el formulario responde 403 (`_motivo_de_rechazo`).
- El scrypt de la clave tiene su propio cupo de un cálculo a la vez (`_cupo_de_hash`), separado del de
  inicio de sesión: quien inunde el formulario no deja sin entrar a los operadores.
- Entre el resumen y la confirmación el servidor guarda un borrador (`borradores.py`): al HTML solo
  viaja su identificador, no los datos ni el hash de la clave.
"""

from __future__ import annotations

import asyncio
import threading
import weakref
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ...nucleo import datos, limite, seudonimo
from ...nucleo.claims import ROL_COMERCIANTE, ROL_CONSULTA, SIN_CLAIMS, Claims
from ...nucleo.datos import esquema
from ...nucleo.datos.protocolo import Sesion
from ...nucleo.lectura import errores_http, router_de_lectura
from ...nucleo.sesion import claims_actuales
from ..identidad import contrato as identidad
from . import contrato, html, imagen_qr, motor, seguridad
from .borradores import BorradoresDelServidor, es_identificador

router = router_de_lectura("registro", {"negocios": "negocio"})

MAX_CUERPO_BYTES = 64 * 1024
LIMITE_ENVIOS_POR_MINUTO = 5  # por IP, en todo el formulario público
CUPO_DE_HASH = 1  # cálculos de scrypt a la vez del formulario (cada uno usa 128 MiB con el costo de producción)
ESPERA_CUPO_SEGUNDOS = 3.0  # lo que espera un resumen por su cupo antes de responder 503
MENSAJE_USE_PORTAL = "Este formulario es para quien se registra por su cuenta. Use el portal de su entidad."
MENSAJE_YA_REGISTRADO = "Usted ya tiene un registro en TRAZA."
MENSAJE_BORRADOR_VENCIDO = (
    "Su resumen venció o ya no está disponible. Por seguridad, escriba de nuevo sus datos y su clave."
)
MENSAJE_OCUPADO = "El servidor está atendiendo otros registros. Intente de nuevo en unos segundos."

_CABECERAS_PAGINA = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    # `same-origin` y no `no-referrer`: con `no-referrer` el navegador envía `Origin: null` en los formularios.
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
        "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
}


@dataclass
class ContextoWeb:
    """Dependencias configurables del flujo web (permite pruebas aisladas sin tocar otros carriles)."""

    limitador: seguridad.LimitadorFrecuencia
    idempotencia: motor.RegistroIdempotencia
    borradores: BorradoresDelServidor
    adaptadores: motor.AdaptadoresRegistro
    abrir_sesion: Callable[[Claims], AbstractContextManager[Sesion]]


_contexto_web = ContextoWeb(
    limitador=seguridad.LimitadorFrecuencia(limite=LIMITE_ENVIOS_POR_MINUTO, ventana_segundos=60),
    idempotencia=motor.IDEMPOTENCIA_DEFECTO,
    borradores=BorradoresDelServidor(),
    adaptadores=motor.AdaptadoresRegistro(),
    abrir_sesion=datos.sesion,
)


def obtener_contexto_web() -> ContextoWeb:
    return _contexto_web


async def _claims_de_sesion(request: Request, response: Response) -> Claims | None:
    """Los claims de la sesión de la petición, vía `claims_actuales` (la real o, fuera de production, la simulada).

    Sin sesión devuelve None: es una persona que se registra por su cuenta. Otro fallo (por ejemplo un CSRF
    de sesión que no coincide) se propaga tal cual.
    """
    try:
        return await claims_actuales(request, response)
    except HTTPException as exc:
        if exc.status_code == 401:
            return None
        raise


# ------------------------------------------------------------------ lectura del envío y respuestas

@dataclass(frozen=True)
class _Envio:
    campos: dict[str, list[str]]
    llave: str  # la del navegador (su cookie) o una nueva si no traía
    llave_nueva: bool


def _llave_del_navegador(request: Request) -> tuple[str, bool]:
    existente = request.cookies.get(seguridad.COOKIE_FORMULARIO)
    if seguridad.es_llave_de_formulario(existente):
        return str(existente), False
    return seguridad.nueva_llave_de_formulario(), True


async def _leer_envio(request: Request) -> _Envio:
    """Parsea `application/x-www-form-urlencoded` con la biblioteca estándar (sin python-multipart)."""
    crudo = await request.body()
    if len(crudo) > MAX_CUERPO_BYTES:
        raise HTTPException(status_code=413, detail="El envío es demasiado grande.")
    campos = parse_qs(crudo.decode("utf-8", errors="replace"), keep_blank_values=True, max_num_fields=200)
    llave, nueva = _llave_del_navegador(request)
    return _Envio(campos, llave, nueva)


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


def _valores_de_borrador(b: motor.BorradorRegistro) -> dict[str, object]:
    """Lo declarado en un borrador, para volver al formulario sin la clave."""
    return {
        "nombre": b.nombre,
        "nombre_negocio": b.nombre_negocio,
        "ciudad": b.ciudad,
        "barrio": b.barrio,
        "direccion": b.direccion,
        "afectaciones": list(b.afectaciones),
        "necesidades": list(b.necesidades),
        "detalle_libre": b.detalle_libre,
        "telefono": b.telefono,
        "tipo_documento": b.tipo_documento,
        "numero_documento": b.numero_documento,
    }


def _borrador_desde_campos(campos: dict[str, list[str]]) -> motor.BorradorRegistro:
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
    )


def _respuesta_html(
    contenido: str, envio: _Envio | None = None, *, status_code: int = 200, headers: dict[str, str] | None = None
) -> HTMLResponse:
    cabeceras = dict(_CABECERAS_PAGINA)
    if headers:
        cabeceras.update(headers)
    respuesta = HTMLResponse(content=contenido, status_code=status_code, headers=cabeceras)
    if envio is not None and envio.llave_nueva:
        _poner_cookie_formulario(respuesta, envio.llave)
    return respuesta


def _poner_cookie_formulario(respuesta: Response, llave: str) -> None:
    """La llave del navegador: prefijo `__Host-` (Secure, sin Domain, Path=/), HttpOnly y SameSite=Strict."""
    respuesta.set_cookie(
        seguridad.COOKIE_FORMULARIO,
        llave,
        max_age=seguridad.TTL_CSRF_SEGUNDOS,
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )


def _formulario_con_mensaje(
    envio: _Envio,
    mensaje: str,
    *,
    status_code: int,
    valores: dict[str, object] | None = None,
    errores: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> HTMLResponse:
    return _respuesta_html(
        html.render_formulario(
            valores if valores is not None else _valores_vista(envio.campos),
            errores or {},
            seguridad.generar_token_csrf(envio.llave),
            mensaje_general=mensaje,
            pedir_clave_de_nuevo=True,
        ),
        envio,
        status_code=status_code,
        headers=headers,
    )


def _verificar_envio(request: Request, envio: _Envio) -> HTMLResponse | None:
    """Origen, CSRF atado al navegador y límite de frecuencia, en ese orden. None si todo está en regla."""
    if not seguridad.origen_permitido(
        origen=request.headers.get("origin"),
        host=request.headers.get("host"),
        sec_fetch_site=request.headers.get("sec-fetch-site"),
    ):
        return _formulario_con_mensaje(
            envio, "Solicitud rechazada: el envío no salió de esta página.", status_code=403, valores={}
        )
    llave_recibida = None if envio.llave_nueva else envio.llave
    if not seguridad.validar_token_csrf(_uno(envio.campos, "csrf_token"), llave_recibida):
        return _formulario_con_mensaje(
            envio, "Solicitud rechazada: token de seguridad inválido o expirado.", status_code=403
        )
    permitido, espera = _contexto_web.limitador.verificar(limite.ip_cliente(request))
    if not permitido:
        return _formulario_con_mensaje(
            envio,
            "Demasiados envíos seguidos. Espere unos segundos e intente de nuevo.",
            status_code=429,
            headers={"Retry-After": str(espera)},
        )
    return None


_cupos_lock = threading.Lock()
_cupos: dict[int, tuple[weakref.ref[asyncio.AbstractEventLoop], asyncio.Semaphore]] = {}


def _cupo_de_hash() -> asyncio.Semaphore:
    """El cupo de scrypt del formulario en el bucle de eventos en curso (uno por bucle, como el del núcleo).

    Es propio del módulo y no el de `nucleo.limite`: ese es el de inicio de sesión, y compartirlo dejaría
    que cualquiera, sin sesión, ocupara el cupo y dejara sin poder entrar a los operadores.
    """
    bucle = asyncio.get_running_loop()
    with _cupos_lock:
        for clave in [c for c, (ref, _) in _cupos.items() if ref() is None]:
            del _cupos[clave]  # bucles ya cerrados
        actual = _cupos.get(id(bucle))
        if actual is None or actual[0]() is not bucle:
            actual = (weakref.ref(bucle), asyncio.Semaphore(CUPO_DE_HASH))
            _cupos[id(bucle)] = actual
        return actual[1]


async def _validar_con_cupo(borrador: motor.BorradorRegistro) -> motor.ResultadoValidacion | None:
    """Valida en el pool de hilos con el cupo propio del formulario (el scrypt es caro). None si no hubo cupo."""
    semaforo = _cupo_de_hash()
    try:
        await asyncio.wait_for(semaforo.acquire(), timeout=ESPERA_CUPO_SEGUNDOS)
    except TimeoutError:
        return None
    try:
        return await run_in_threadpool(motor.validar_borrador, borrador)
    finally:
        semaforo.release()


def _motivo_de_rechazo(claims: Claims | None) -> str | None:
    """Por qué una sesión no puede usar este formulario, o None si puede.

    Es el canal del registro por cuenta propia. Quien llega con sesión de entidad, administrador, consulta
    o entregador no registra aquí: el beneficiario quedaría en el padrón de la entidad, sin persona detrás.
    Un comerciante con registro vigente tampoco: un segundo beneficiario le rompería el enlace de acceso.
    """
    if claims is None:
        return None
    if claims.rol != ROL_COMERCIANTE:
        return MENSAJE_USE_PORTAL
    with _contexto_web.abrir_sesion(claims) as sesion:
        return MENSAJE_YA_REGISTRADO if identidad.listar_beneficiarios(sesion) else None


async def _rechazo_por_sesion(claims: Claims | None) -> HTMLResponse | None:
    if claims is None:
        return None
    motivo = await run_in_threadpool(_motivo_de_rechazo, claims)
    if motivo is None:
        return None
    return _respuesta_html(html.render_rechazo(motivo), status_code=403)


# ------------------------------------------------------------------ flujo web

@router.get("/web", response_class=HTMLResponse, name="formulario_registro_web", include_in_schema=False)
@router.get("/web/formulario", response_class=HTMLResponse, name="formulario_registro_web_alias", include_in_schema=False)
async def ver_formulario(request: Request, claims: Claims | None = Depends(_claims_de_sesion)) -> HTMLResponse:
    """Formulario web inicial sin JavaScript (CA-1, CA-17). Deja la cookie que ata el CSRF a este navegador."""
    rechazo = await _rechazo_por_sesion(claims)
    if rechazo is not None:
        return rechazo
    llave, nueva = _llave_del_navegador(request)
    envio = _Envio({}, llave, nueva)
    return _respuesta_html(html.render_formulario({}, {}, seguridad.generar_token_csrf(llave)), envio)


@router.post("/web/resumen", response_class=HTMLResponse, name="resumen_registro_web", include_in_schema=False)
async def revisar_resumen(request: Request, claims: Claims | None = Depends(_claims_de_sesion)) -> HTMLResponse:
    """Valida los campos y muestra el resumen confirmable sin guardar nada aún (CA-2, CA-6, CA-7)."""
    envio = await _leer_envio(request)
    bloqueo = _verificar_envio(request, envio)
    if bloqueo is not None:
        return bloqueo
    rechazo = await _rechazo_por_sesion(claims)
    if rechazo is not None:
        return rechazo

    borrador = _borrador_desde_campos(envio.campos)
    validacion = await _validar_con_cupo(borrador)
    if validacion is None:
        return _formulario_con_mensaje(envio, MENSAJE_OCUPADO, status_code=503, headers={"Retry-After": "5"})
    token = seguridad.generar_token_csrf(envio.llave)
    if not validacion.valido or validacion.datos is None:
        return _respuesta_html(
            html.render_formulario(
                _valores_vista(envio.campos),
                validacion.errores,
                token,
                pedir_clave_de_nuevo=True,
            ),
            envio,
            status_code=400,
        )

    borrador_id = _contexto_web.borradores.guardar(envio.llave, borrador, validacion.datos.clave_hash)
    return _respuesta_html(html.render_resumen(validacion.datos, borrador_id, token), envio)


@router.post("/web/corregir", response_class=HTMLResponse, name="corregir_registro_web", include_in_schema=False)
async def corregir_formulario(request: Request) -> HTMLResponse:
    """Devuelve al formulario con lo declarado y pidiendo de nuevo la clave (CA-3).

    El borrador se descarta: al volver a enviar se crea otro con lo corregido.
    """
    envio = await _leer_envio(request)
    bloqueo = _verificar_envio(request, envio)
    if bloqueo is not None:
        return bloqueo
    borrador_id = _uno(envio.campos, "borrador")
    borrador = _contexto_web.borradores.obtener(envio.llave, borrador_id)
    _contexto_web.borradores.quitar(envio.llave, borrador_id)
    if borrador is None:
        return _formulario_con_mensaje(envio, MENSAJE_BORRADOR_VENCIDO, status_code=400, valores={})
    return _respuesta_html(
        html.render_formulario(
            _valores_de_borrador(borrador), {}, seguridad.generar_token_csrf(envio.llave), pedir_clave_de_nuevo=True
        ),
        envio,
    )


def _confirmar_en_hilo(
    claims: Claims | None, borrador: motor.BorradorRegistro
) -> tuple[motor.ResultadoConfirmacion | None, dict[str, str]]:
    """Abre la sesión de datos y confirma. Sin sesión del núcleo, con la identidad de registro propio."""
    contexto = _contexto_web
    quien = claims if claims is not None else motor.claims_de_registro_propio()
    with contexto.abrir_sesion(quien) as sesion:
        return motor.confirmar_registro(
            sesion, borrador, adaptadores=contexto.adaptadores, idempotencia=contexto.idempotencia
        )


@router.post("/web/confirmar", response_class=HTMLResponse, name="confirmar_registro_web", include_in_schema=False)
async def confirmar_web(request: Request, claims: Claims | None = Depends(_claims_de_sesion)) -> HTMLResponse:
    """Exige aviso aceptado y crea el registro en una sola transacción desde el borrador del servidor (CA-4..CA-8)."""
    envio = await _leer_envio(request)
    bloqueo = _verificar_envio(request, envio)
    if bloqueo is not None:
        return bloqueo
    rechazo = await _rechazo_por_sesion(claims)
    if rechazo is not None:
        return rechazo

    contexto = _contexto_web
    token = seguridad.generar_token_csrf(envio.llave)
    borrador_id = _uno(envio.campos, "borrador")
    clave_idem = BorradoresDelServidor.clave_interna(envio.llave, borrador_id) if es_identificador(borrador_id) else ""

    # CL-1 / CL-3: un envío repetido recibe el mismo resultado y no crea otro registro.
    previo = contexto.idempotencia.obtener(clave_idem)
    if previo is not None:
        return _respuesta_html(
            html.render_perfil(replace(previo, estado="duplicado_idempotente")), envio, status_code=200
        )

    borrador = contexto.borradores.obtener(envio.llave, borrador_id)
    if borrador is None:
        return _formulario_con_mensaje(envio, MENSAJE_BORRADOR_VENCIDO, status_code=400, valores={})

    acepta = _uno(envio.campos, "acepta_tratamiento") in ("1", "true", "on", "si")
    if not acepta:
        # CA-5: falta aceptar el aviso -> permanece en el resumen y no guarda nada.
        previa = motor.validar_borrador(borrador)
        if previa.datos is None:
            contexto.borradores.quitar(envio.llave, borrador_id)
            return _formulario_con_mensaje(
                envio, MENSAJE_BORRADOR_VENCIDO, status_code=400, valores=_valores_de_borrador(borrador),
                errores=previa.errores,
            )
        return _respuesta_html(
            html.render_resumen(
                previa.datos,
                borrador_id,
                token,
                error_aviso="Debe aceptar el aviso de tratamiento de datos para confirmar.",
            ),
            envio,
            status_code=400,
        )

    try:
        resultado, errores = await run_in_threadpool(_confirmar_en_hilo, claims, replace(borrador, acepta_tratamiento=True))
    except motor.DocumentoYaRegistrado:
        contexto.idempotencia.olvidar(clave_idem)
        contexto.borradores.quitar(envio.llave, borrador_id)
        # CA-15: respuesta fija sin revelar datos del registro existente.
        return _respuesta_html(html.render_documento_existente(motor.MENSAJE_DOCUMENTO_EXISTENTE), envio, status_code=409)
    except motor.ErrorPersistenciaRegistro as exc:
        # CL-8: fallo de persistencia -> 503 conservando respuestas menos la clave.
        contexto.idempotencia.olvidar(clave_idem)
        contexto.borradores.quitar(envio.llave, borrador_id)
        return _formulario_con_mensaje(
            envio, str(exc), status_code=503, valores=_valores_de_borrador(borrador)
        )
    except Exception:
        contexto.idempotencia.olvidar(clave_idem)
        raise

    contexto.borradores.quitar(envio.llave, borrador_id)
    if errores or resultado is None:
        return _formulario_con_mensaje(
            envio, "Revise los campos marcados.", status_code=400, valores=_valores_de_borrador(borrador), errores=errores
        )

    if resultado.estado == "documento_existente":
        # CA-15: respuesta fija sin revelar datos del registro existente.
        return _respuesta_html(html.render_documento_existente(resultado.mensaje), envio, status_code=409)

    return _respuesta_html(html.render_perfil(resultado), envio, status_code=200)


# --------------------------------------------------- seguir mi apoyo sin cuenta (#108)

def _consultar_solicitud(numero_solicitud: str, telefono: str) -> dict[str, Any] | None:
    """Estado de las entregas de una solicitud, o None si el número o el teléfono no coinciden.

    La búsqueda se hace sin sesión a través de `identidad.buscar_solicitud` (función con
    permisos propios) y devuelve solo la vista pública: estado, entidad, apoyo y fecha.
    """
    numero = identidad.normalizar_numero_solicitud(numero_solicitud)
    try:
        indices = [indice for indice, _ in seudonimo.indices_ciegos_candidatos("telefono", telefono)]
    except (seudonimo.ContactoInvalido, ValueError):
        indices = []
    if numero is None or not indices:
        return None
    with datos.sesion(SIN_CLAIMS) as s:
        encontrado = identidad.buscar_solicitud(s, numero, indices)
    if encontrado is None:
        return None
    beneficiario_id, organizacion_id = encontrado
    from ..entregas import contrato as entregas_contrato

    with datos.sesion(Claims(organizacion_id=UUID(organizacion_id), rol=ROL_CONSULTA)) as s:
        apoyos = entregas_contrato.estado_de_solicitud(s, UUID(beneficiario_id))
    return {
        "numero_solicitud": identidad.formatear_numero_solicitud(numero),
        "apoyos": [
            {"estado": a["estado"], "entidad": a["entidad"], "apoyo": a["apoyo"], "fecha": a["fecha"]}
            for a in apoyos
        ],
    }


class SeguimientoEntrada(BaseModel):
    numero_solicitud: str = Field(min_length=1, max_length=32)
    telefono: str = Field(min_length=1, max_length=20)


@router.post("/seguimiento")
def seguir_mi_apoyo(entrada: SeguimientoEntrada, request: Request, response: Response) -> dict[str, Any]:
    """Consulta pública del estado de una solicitud con número y teléfono (#108).

    La misma respuesta (404 y el mismo texto) para un número inexistente y para uno
    correcto con teléfono equivocado. Limitada por IP.
    """
    response.headers["cache-control"] = "no-store"
    permitido, espera = _SEGUIMIENTO_POR_IP.verificar(limite.ip_cliente(request))
    if not permitido:
        raise _demasiadas(espera)
    resultado = _consultar_solicitud(entrada.numero_solicitud, entrada.telefono)
    if resultado is None:
        raise HTTPException(status_code=404, detail=MENSAJE_SEGUIMIENTO_NO_ENCONTRADO)
    return resultado


@router.get("/web/seguimiento", response_class=HTMLResponse, name="seguimiento_web", include_in_schema=False)
def ver_seguimiento_web() -> HTMLResponse:
    """Formulario sin JavaScript para "seguir mi apoyo" con número y teléfono (#108)."""
    return _respuesta_html(html.render_seguimiento_form())


@router.post("/web/seguimiento", response_class=HTMLResponse, name="consultar_seguimiento_web", include_in_schema=False)
async def consultar_seguimiento_web(request: Request) -> HTMLResponse:
    """Consulta sin JavaScript. Sin CSRF: no escribe nada; el origen y el límite por IP la protegen."""
    envio = await _leer_envio(request)
    if not seguridad.origen_permitido(
        origen=request.headers.get("origin"),
        host=request.headers.get("host"),
        sec_fetch_site=request.headers.get("sec-fetch-site"),
    ):
        return _respuesta_html(
            html.render_seguimiento_form(error="Solicitud rechazada: el envío no salió de esta página."),
            status_code=403,
        )
    permitido, espera = _SEGUIMIENTO_POR_IP.verificar(limite.ip_cliente(request))
    if not permitido:
        return _respuesta_html(
            html.render_seguimiento_form(error=MENSAJE_SEGUIMIENTO_OCUPADO),
            status_code=429,
            headers={"Retry-After": str(espera)},
        )
    numero = _uno(envio.campos, "numero_solicitud")
    telefono = _uno(envio.campos, "telefono")
    resultado = await run_in_threadpool(_consultar_solicitud, numero, telefono)
    if resultado is None:
        return _respuesta_html(
            html.render_seguimiento_form(
                numero=numero, telefono=telefono, error=MENSAJE_SEGUIMIENTO_NO_ENCONTRADO
            ),
            status_code=404,
        )
    return _respuesta_html(html.render_seguimiento_resultado(resultado))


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
# Seguimiento sin cuenta (#108): 10 intentos por IP cada 15 minutos. La misma
# respuesta para número y teléfono incorrectos, exista o no el número.
_SEGUIMIENTO_POR_IP = seguridad.LimitadorFrecuencia(limite=10, ventana_segundos=900)
MENSAJE_SEGUIMIENTO_NO_ENCONTRADO = (
    "No encontramos una solicitud con esos datos. Revise el número y el teléfono e intente de nuevo."
)
MENSAJE_SEGUIMIENTO_OCUPADO = "Demasiadas consultas seguidas. Espere unos minutos e intente de nuevo."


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


@router.get("/web/mi-qr", response_class=HTMLResponse, name="mi_qr_web", include_in_schema=False)
async def ver_mi_qr_web(
    request: Request,
    response: Response,
    claims: Claims = Depends(claims_actuales),
) -> HTMLResponse:
    """Vista HTML sin JavaScript del QR propio con SVG incrustado y `Cache-Control: no-store` (CA-1, CA-12, CL-4)."""
    from ...nucleo import sesion as sesion_nucleo

    sesion_real = sesion_nucleo.resolver(request)
    csrf_token = sesion_real.csrf if sesion_real is not None else None
    if claims.rol != ROL_COMERCIANTE:
        return _respuesta_html(
            html.render_mi_qr(estado="sin_registro", codigo=None, svg=None, csrf_token=csrf_token),
            status_code=403,
        )
    with errores_http(), datos.sesion(claims) as s:
        info = contrato.qr_del_comerciante(s)
    codigo = info["codigo"]
    svg = None if codigo is None else imagen_qr.svg_del_codigo(codigo)
    return _respuesta_html(
        html.render_mi_qr(estado=info["estado"], codigo=codigo, svg=svg, csrf_token=csrf_token),
        status_code=200,
    )


@router.post("/web/mi-qr/revocar", response_class=HTMLResponse, name="revocar_mi_qr_web", include_in_schema=False)
async def revocar_mi_qr_web(
    request: Request,
    response: Response,
    claims: Claims = Depends(claims_actuales),
) -> HTMLResponse:
    """Revoca el QR propio sin JavaScript con motivo y emite uno nuevo en la misma transacción (CA-11)."""
    from ...nucleo import sesion as sesion_nucleo

    sesion_real = sesion_nucleo.resolver(request)
    csrf_token = sesion_real.csrf if sesion_real is not None else None
    if claims.rol != ROL_COMERCIANTE:
        return _respuesta_html(
            html.render_mi_qr(estado="sin_registro", codigo=None, svg=None, csrf_token=csrf_token),
            status_code=403,
        )
    campos = (await _leer_envio(request)).campos
    motivo = _uno(campos, "motivo").strip()
    if not motivo:
        with errores_http(), datos.sesion(claims) as s:
            info = contrato.qr_del_comerciante(s)
        codigo = info["codigo"]
        svg = None if codigo is None else imagen_qr.svg_del_codigo(codigo)
        return _respuesta_html(
            html.render_mi_qr(
                estado=info["estado"],
                codigo=codigo,
                svg=svg,
                csrf_token=csrf_token,
                error="Debe escribir un motivo para revocar su código QR.",
            ),
            status_code=400,
        )
    with errores_http(), datos.sesion(claims) as s:
        actual = contrato.qr_del_comerciante(s)
        nuevo = contrato.revocar_qr(s, UUID(actual["beneficiario_id"]), motivo)
    svg = imagen_qr.svg_del_codigo(nuevo)
    return _respuesta_html(
        html.render_mi_qr(
            estado="vigente",
            codigo=nuevo,
            svg=svg,
            csrf_token=csrf_token,
            mensaje="Su código QR anterior fue revocado y ya tiene uno nuevo vigente.",
        ),
        status_code=200,
    )
