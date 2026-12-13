"""Rutas HTTP del chat de registro (issue #23), montadas bajo /api/conversacion.

El chat lo usa una persona que todavía no tiene cuenta. Si la petición trae la sesión simulada
(cabeceras X-Traza-*), se usa; si no, la conversación corre con una sesión de comerciante nuevo,
igual que el formulario web sin JavaScript, para que el registro confirmado entre al registro
ciudadano (decisión del carril 3 en el PR #65; el #43 tiene pendiente que la identidad salga
solo de `nucleo.sesion`). El identificador de la conversación es aleatorio y viaja en la cabecera
`X-Traza-Conversacion`, nunca en la dirección: así no queda en los registros de acceso del proxy.
No hay lectura por GET; cada POST devuelve el estado completo.

Cada cliente tiene un tope de 60 mensajes por hora (CL-12). Las respuestas no se guardan en caché.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from ...nucleo import datos, limite
from ...nucleo.claims import ROL_COMERCIANTE, Claims
from ...nucleo.datos.protocolo import Sesion, ValorInvalido
from ...nucleo.lectura import errores_http
from . import canal_mensajeria, contrato, kapso, telegram, whatsapp
from .capacidades import MAXIMO_BYTES_AUDIO
from .puerta import RegistroNoDisponible

router = APIRouter(tags=["conversacion"])
log = logging.getLogger("traza.conversacion")

MENSAJES_POR_HORA = 60
_SIN_CACHE = {"cache-control": "no-store"}
MENSAJE_REGISTRO_NO_DISPONIBLE = "El registro por chat todavía no está disponible. Puede registrarse con el formulario web."


class _Tope:
    """Ventana deslizante de una hora por cliente."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._eventos: dict[str, deque[float]] = {}

    def permitir(self, cliente: str, maximo: int = MENSAJES_POR_HORA) -> bool:
        ahora = time.monotonic()
        with self._lock:
            cola = self._eventos.setdefault(cliente, deque())
            while cola and cola[0] <= ahora - 3600:
                cola.popleft()
            if len(cola) >= maximo:
                return False
            cola.append(ahora)
            return True

    def reiniciar(self) -> None:
        with self._lock:
            self._eventos.clear()


TOPE = _Tope()


def _claims(request: Request) -> Claims:
    cab = request.headers
    usuario, organizacion, rol = cab.get("x-traza-usuario"), cab.get("x-traza-organizacion"), cab.get("x-traza-rol")
    if usuario and rol:
        try:
            return Claims(usuario_id=UUID(usuario), organizacion_id=UUID(organizacion) if organizacion else None, rol=rol)
        except ValueError:
            raise HTTPException(status_code=401, detail="Sesión inválida.", headers=_SIN_CACHE) from None
    return Claims(usuario_id=uuid4(), organizacion_id=None, rol=ROL_COMERCIANTE)


@contextmanager
def _sesion(request: Request, *, contar: bool = True) -> Iterator[Sesion]:
    if contar and not TOPE.permitir(limite.agrupar_cliente(limite.ip_cliente(request))):
        raise HTTPException(
            status_code=429, detail="Envió muchos mensajes seguidos. Espere un momento e intente de nuevo.",
            headers={**_SIN_CACHE, "retry-after": "60"},
        )
    try:
        with errores_http(), datos.sesion(_claims(request)) as s:
            yield s
    except RegistroNoDisponible:
        raise HTTPException(status_code=503, detail=MENSAJE_REGISTRO_NO_DISPONIBLE, headers=_SIN_CACHE) from None


_CONVERSACION = Header(..., alias="X-Traza-Conversacion", description="Identificador de la conversación.")


class Apertura(BaseModel):
    canal: str = "chat"


class Texto(BaseModel):
    texto: str = Field(min_length=1, max_length=2000)


class Aviso(BaseModel):
    acepta: bool


class Campo(BaseModel):
    campo: str = Field(min_length=1, max_length=40)
    valor: str = Field(max_length=500)


class Confirmacion(BaseModel):
    acepta_tratamiento: bool


@router.get("/aviso")
def aviso(request: Request, response: Response) -> dict[str, Any]:
    """El aviso previo armado desde los proveedores configurados y qué capacidades están activas."""
    response.headers.update(_SIN_CACHE)
    with _sesion(request, contar=False) as s:
        return contrato.aviso_previo(s)


@router.post("/conversaciones", status_code=201)
def abrir(entrada: Apertura, request: Request, response: Response) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.iniciar_conversacion(s, canal=entrada.canal)


@router.post("/aviso")
def responder_aviso(entrada: Aviso, request: Request, response: Response, id: UUID = _CONVERSACION) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.responder_aviso(s, conversacion_id=id, acepta=entrada.acepta)


@router.post("/mensajes")
def mensaje(
    entrada: Texto, request: Request, response: Response, id: UUID = _CONVERSACION,
    idempotency_key: str | None = Header(default=None, max_length=100),
) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.procesar_mensaje(s, conversacion_id=id, texto=entrada.texto, clave_idempotencia=idempotency_key)


@router.post("/audio")
async def audio(
    request: Request, response: Response, id: UUID = _CONVERSACION,
    idempotency_key: str | None = Header(default=None, max_length=100),
) -> dict[str, Any]:
    """Nota de voz como cuerpo crudo (Content-Type: audio/...). Se lee por partes en memoria, con
    tope de tamaño, sin multipart: así nunca se vuelca a un archivo temporal (CA-9, ADR 0005)."""
    response.headers.update(_SIN_CACHE)
    partes: list[bytes] = []
    total = 0
    async for parte in request.stream():
        total += len(parte)
        if total > MAXIMO_BYTES_AUDIO:
            partes = [b"\0" * (MAXIMO_BYTES_AUDIO + 1)]  # basta para que el contrato lo rechace por tamaño
            break
        partes.append(parte)
    contenido = b"".join(partes)
    tipo = request.headers.get("content-type")
    with _sesion(request) as s:
        return contrato.procesar_mensaje(s, conversacion_id=id, audio=contenido, tipo_mime=tipo, clave_idempotencia=idempotency_key)


@router.post("/campos")
def campo(entrada: Campo, request: Request, response: Response, id: UUID = _CONVERSACION) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.corregir_campo(s, conversacion_id=id, campo=entrada.campo, valor=entrada.valor)


@router.post("/confirmacion")
def confirmacion(
    entrada: Confirmacion, request: Request, response: Response, id: UUID = _CONVERSACION,
    idempotency_key: str = Header(..., min_length=8, max_length=100),
) -> dict[str, Any]:
    response.headers.update(_SIN_CACHE)
    with _sesion(request) as s:
        return contrato.confirmar(s, conversacion_id=id, acepta_tratamiento=entrada.acepta_tratamiento, clave_idempotencia=idempotency_key)


_MENSAJERIA_LOCK = threading.Lock()
_SESIONES_MENSAJERIA: dict[tuple[str, str], tuple[UUID, UUID]] = {}
_EVENTOS_MENSAJERIA_VISTOS: deque[tuple[str, str]] = deque(maxlen=5000)


def _clave_remitente(remitente: str, secreto: str) -> str:
    return hmac.new(secreto.encode("utf-8"), remitente.encode("utf-8"), hashlib.sha256).hexdigest()


def _mensajes_traza_del_turno(estado: dict[str, Any]) -> str:
    """Devuelve las respuestas de TRAZA generadas después del último mensaje del comerciante."""
    mensajes = estado.get("mensajes") or []
    recientes: list[str] = []
    for item in reversed(mensajes):
        if item.get("de") != "traza":
            break
        texto = str(item.get("texto") or "").strip()
        if texto:
            recientes.append(texto)
    return "\n\n".join(reversed(recientes))


def procesar_evento_de_adaptador(
    adaptador: canal_mensajeria.AdaptadorMensajeria,
    payload: dict[str, Any],
    *,
    enviar: bool = True,
) -> list[dict[str, Any]]:
    """Procesa eventos normalizados de cualquier adaptador sobre el mismo motor (ADR 0004, 0014)."""
    entrantes = adaptador.extraer_entrantes(payload)
    resultados: list[dict[str, Any]] = []
    secreto = adaptador.secreto_sesion()

    for msg in entrantes:
        clave_evento = (adaptador.canal, msg.id_evento)
        with _MENSAJERIA_LOCK:
            if clave_evento in _EVENTOS_MENSAJERIA_VISTOS:
                resultados.append(
                    {"procesado": False, "motivo": "duplicado", "id_evento": msg.id_evento, "canal": adaptador.canal}
                )
                continue
            clave_sesion = (adaptador.canal, _clave_remitente(msg.remitente, secreto))
            actual = _SESIONES_MENSAJERIA.get(clave_sesion)

        if msg.es_inicio or actual is None:
            usuario_id = actual[0] if actual else uuid4()
            claims = Claims(usuario_id=usuario_id, organizacion_id=None, rol=ROL_COMERCIANTE)
            with errores_http(), datos.sesion(claims) as s:
                estado = contrato.iniciar_conversacion(s, canal=adaptador.canal)
                cid = UUID(str(estado["conversacion_id"]))
            with _MENSAJERIA_LOCK:
                _SESIONES_MENSAJERIA[clave_sesion] = (usuario_id, cid)
            texto_respuesta = _mensajes_traza_del_turno(estado)
            fase = estado.get("fase")
        else:
            usuario_id, cid = actual
            claims = Claims(usuario_id=usuario_id, organizacion_id=None, rol=ROL_COMERCIANTE)
            fase = None
            if msg.audio_id:
                try:
                    audio_bytes = adaptador.descargar_audio(msg.audio_id)
                except (telegram.ErrorTelegram, kapso.ErrorKapso, NotImplementedError):
                    texto_respuesta = "No pudimos leer su nota de voz. Escriba su respuesta o inténtelo de nuevo."
                else:
                    with errores_http(), datos.sesion(claims) as s:
                        estado = contrato.procesar_mensaje(
                            s,
                            conversacion_id=cid,
                            audio=audio_bytes,
                            tipo_mime=msg.audio_mime,
                            clave_idempotencia=msg.id_evento,
                        )
                    texto_respuesta = _mensajes_traza_del_turno(estado)
                    fase = estado.get("fase")
            elif msg.texto:
                with errores_http(), datos.sesion(claims) as s:
                    estado = contrato.procesar_mensaje(
                        s,
                        conversacion_id=cid,
                        texto=msg.texto,
                        clave_idempotencia=msg.id_evento,
                    )
                texto_respuesta = _mensajes_traza_del_turno(estado)
                fase = estado.get("fase")
            else:
                texto_respuesta = "Por ahora recibimos texto o notas de voz. Escriba su respuesta."

        with _MENSAJERIA_LOCK:
            _EVENTOS_MENSAJERIA_VISTOS.append(clave_evento)

        if enviar and texto_respuesta:
            adaptador.enviar_respuesta(msg.remitente, texto_respuesta)
        resultados.append(
            {
                "procesado": True,
                "canal": adaptador.canal,
                "id_evento": msg.id_evento,
                "fase": fase,
                "respuesta": texto_respuesta,
            }
        )
    return resultados


def procesar_actualizacion_telegram(
    payload: dict[str, Any],
    *,
    cfg: telegram.ConfiguracionTelegram | None = None,
    enviar: bool = True,
) -> dict[str, Any]:
    """Procesa un `Update` de Telegram (compartido por el webhook y el polling local)."""
    adaptador = telegram.AdaptadorTelegram(config=cfg)
    resultados = procesar_evento_de_adaptador(adaptador, payload, enviar=enviar)
    if not resultados:
        return {"procesado": False, "motivo": "sin_mensaje"}
    primero = resultados[0]
    salida: dict[str, Any] = {
        "procesado": primero["procesado"],
        "update_id": int(primero["id_evento"]),
    }
    if "motivo" in primero:
        salida["motivo"] = primero["motivo"]
    if "respuesta" in primero:
        salida["respuesta"] = primero["respuesta"]
    return salida


@router.post("/telegram/webhook", include_in_schema=False)
async def telegram_recibir(request: Request, response: Response) -> dict[str, Any]:
    """Recibe actualizaciones de Telegram Bot API validando `X-Telegram-Bot-Api-Secret-Token` (ADR 0014)."""
    response.headers.update(_SIN_CACHE)
    adaptador = telegram.AdaptadorTelegram()
    if not adaptador.activo_para_webhook():
        raise HTTPException(status_code=503, detail="Canal Telegram no configurado o inactivo.", headers=_SIN_CACHE)

    cuerpo = await request.body()
    if not adaptador.verificar_webhook(cuerpo, request.headers):
        raise HTTPException(status_code=403, detail="Token secreto de webhook inválido.", headers=_SIN_CACHE)

    try:
        payload = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE) from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE)

    try:
        return procesar_actualizacion_telegram(payload, cfg=adaptador._cfg(), enviar=True)
    except RegistroNoDisponible:
        raise HTTPException(status_code=503, detail=MENSAJE_REGISTRO_NO_DISPONIBLE, headers=_SIN_CACHE) from None
    except telegram.ErrorTelegram:
        raise HTTPException(
            status_code=502, detail="No se pudo entregar la respuesta en Telegram.", headers=_SIN_CACHE
        ) from None


@router.get("/whatsapp/webhook", include_in_schema=False)
def whatsapp_verificar(request: Request) -> PlainTextResponse:
    """Verificación del reto de Meta WhatsApp Cloud API (apagado si el canal activo es Telegram)."""
    adaptador = whatsapp.AdaptadorWhatsApp()
    if not adaptador.activo_para_verificacion():
        raise HTTPException(status_code=503, detail="Canal WhatsApp no configurado o inactivo.", headers=_SIN_CACHE)
    token = adaptador._cfg().get("verify_token", "")
    modo = request.query_params.get("hub.mode", "")
    recibido = request.query_params.get("hub.verify_token", "")
    reto = request.query_params.get("hub.challenge", "")
    if modo == "subscribe" and hmac.compare_digest(recibido, token):
        return PlainTextResponse(reto, headers=_SIN_CACHE)
    raise HTTPException(status_code=403, detail="Token de verificación inválido.", headers=_SIN_CACHE)


@router.post("/whatsapp/webhook", include_in_schema=False)
async def whatsapp_recibir(request: Request, response: Response) -> dict[str, Any]:
    """Recibe eventos de WhatsApp Cloud API verificando HMAC-SHA256 e idempotencia (ADR 0004, 0014)."""
    response.headers.update(_SIN_CACHE)
    adaptador = whatsapp.AdaptadorWhatsApp()
    if not adaptador.activo_para_webhook():
        raise HTTPException(status_code=503, detail="Canal WhatsApp no configurado o inactivo.", headers=_SIN_CACHE)

    cuerpo = await request.body()
    if not adaptador.verificar_webhook(cuerpo, request.headers):
        raise HTTPException(status_code=403, detail="Firma del webhook inválida.", headers=_SIN_CACHE)

    try:
        payload = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE) from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE)

    try:
        resultados = procesar_evento_de_adaptador(adaptador, payload, enviar=True)
    except RegistroNoDisponible:
        raise HTTPException(status_code=503, detail=MENSAJE_REGISTRO_NO_DISPONIBLE, headers=_SIN_CACHE) from None

    procesados = [
        {"message_id": r["id_evento"], "fase": r.get("fase"), "respuesta": r.get("respuesta", "")}
        for r in resultados
        if r.get("procesado")
    ]
    return {"procesados": len(procesados), "respuestas": procesados}


# ------------------------------------------------------------------ WhatsApp por Kapso con Don Dato
# Por WhatsApp atiende Don Dato con la información de la página (ADR 0015, ADR 0023). La persona
# pasa al registro con REGISTRARME y vuelve a las preguntas con SALIR; al confirmar el registro
# vuelve sola. La primera respuesta a cada persona dice en una línea que escribir o hablar aquí
# es aceptar los términos y el tratamiento de datos de TRAZA. Un texto se responde por escrito; una nota de voz, por escrito y, si la respuesta
# es una ayuda curada, también con la voz de Don Dato. La respuesta libre del modelo nunca va al
# proveedor de voz: puede repetir datos de la persona.

PALABRAS_REGISTRO = ("registrarme", "registrar", "registrarse", "registro", "inscribirme", "inscribir", "inscripcion")
INICIOS_REGISTRO = ("quiero registr", "quiero inscrib", "deseo registr", "deseo inscrib", "me quiero registr", "quisiera registr")
PALABRAS_SALIR = ("salir", "cancelar", "menu", "volver", "preguntas")
SALUDOS = ("hola", "buenas", "buenos dias", "buenas tardes", "buenas noches", "buen dia", "hi", "hello", "inicio", "empezar", "hola don dato")
ACEPTACION_WHATSAPP = (
    "Al escribir o mandar notas de voz por este chat, usted acepta los términos y el tratamiento de datos de TRAZA."
)
PIE_WHATSAPP = "Para inscribir su negocio escriba REGISTRARME. Puede escribir o mandar una nota de voz."
PIE_REGISTRO = "Está en el registro. Escriba SALIR para volver a las preguntas."
SALIO_DEL_REGISTRO = (
    "Salió del registro. Si no alcanzó a confirmar el resumen, su inscripción no quedó guardada. ¿En qué más le ayudo?"
)
REGISTRO_TERMINADO = "Terminó el registro. Si tiene otra pregunta, escríbala."
NO_ESCUCHE = "No pude escuchar su nota de voz. Escríbame su pregunta, por favor."
VOZ_RESPUESTA_LIBRE = "Le dejé la respuesta por escrito."
REGISTRO_NO_DISPONIBLE_WA = "El registro por chat no está disponible en este momento. Puede registrarse con el formulario web."
ERROR_EN_REGISTRO = "Tuvimos un problema con su último mensaje. Escríbalo de nuevo, por favor."
DEMASIADOS = "Recibí muchos mensajes seguidos. Espere un momento y vuelva a escribir."
MENSAJES_WHATSAPP_POR_HORA = 60
NOTAS_WHATSAPP_POR_HORA = 20  # cada nota cuesta transcripción y voz
_MODO_KAPSO: dict[str, str] = {}
_AVISADOS: set[str] = set()  # personas que ya recibieron la línea de aceptación
_VISTOS_ASISTENTE: deque[str] = deque(maxlen=5000)
TOPE_WHATSAPP = _Tope()
TOPE_VOZ_WHATSAPP = _Tope()


def _normal(texto: str) -> str:
    import unicodedata

    sin_tildes = "".join(
        c for c in unicodedata.normalize("NFD", (texto or "").lower()) if unicodedata.category(c) != "Mn"
    )
    return " ".join("".join(c if c.isalnum() else " " for c in sin_tildes).split())


def _pide_registro(texto: str) -> bool:
    """Una orden de registrarse, no una pregunta sobre el registro ("¿qué necesito para registrarme?")."""
    t = _normal(texto)
    for saludo in sorted(SALUDOS, key=len, reverse=True):
        if t.startswith(saludo + " "):
            t = t[len(saludo) + 1:]
            break
    return t in PALABRAS_REGISTRO or any(t.startswith(i) for i in INICIOS_REGISTRO)


def _es_saludo(texto: str) -> bool:
    """Solo un saludo, sin pregunta: "hola, ¿qué ofertas hay?" se responde como pregunta."""
    return _normal(texto) in ("", *SALUDOS)


def _texto_whatsapp(parrafos: list[str], sugerencias: list[str], ofertas: list[dict[str, Any]]) -> str:
    partes = [p.strip() for p in parrafos if str(p or "").strip()]
    for o in ofertas[:5]:
        nombre = str(o.get("nombre") or "").strip()
        if nombre:
            entidad = str(o.get("entidad") or "").strip()
            partes.append(f"• {nombre}" + (f" ({entidad})" if entidad else ""))
    if sugerencias:
        partes.append("También me puede preguntar:\n" + "\n".join(f"• {q}" for q in sugerencias[:4]))
    partes.append(PIE_WHATSAPP)
    return "\n\n".join(partes)


def _recortar_frase(texto: str, maximo: int = 1500) -> str:
    if len(texto) <= maximo:
        return texto
    corte = texto[:maximo]
    fin = corte.rfind(". ")
    return corte[: fin + 1] if fin > maximo // 2 else corte


def _voz_de(adaptador: kapso.AdaptadorKapso, remitente: str, texto_curado: str) -> None:
    """Envía texto curado con la voz de Don Dato. Si la voz está apagada o falla, la respuesta ya va escrita."""
    if not contrato.voz_de_salida_disponible():
        return
    try:
        audio = contrato.sintetizar_voz(_recortar_frase(texto_curado))
        adaptador.enviar_audio(remitente, audio)
    except (ValorInvalido, kapso.ErrorKapso) as exc:
        log.warning("Kapso: no se pudo enviar la respuesta en voz (%s).", type(exc).__name__)


def _con_aceptacion(clave: str, texto: str) -> str:
    """La primera respuesta a cada persona lleva la línea de aceptación; las siguientes no."""
    if clave in _AVISADOS:
        return texto
    _AVISADOS.add(clave)
    return f"{ACEPTACION_WHATSAPP}\n\n{texto}"


def _aceptar_aviso_previo(adaptador: kapso.AdaptadorKapso, clave: str, resultado: dict[str, Any]) -> dict[str, Any]:
    """En WhatsApp el aviso previo del registro se da por aceptado: escribir aquí ya es aceptar.

    Devuelve el resultado con la primera pregunta del registro en lugar del aviso largo.
    """
    with _MENSAJERIA_LOCK:
        sesion_actual = _SESIONES_MENSAJERIA.get((adaptador.canal, clave))
    if sesion_actual is None:
        return resultado
    usuario_id, cid = sesion_actual
    claims = Claims(usuario_id=usuario_id, organizacion_id=None, rol=ROL_COMERCIANTE)
    with datos.sesion(claims) as s:
        vista = contrato.responder_aviso(s, conversacion_id=cid, acepta=True)
    mensajes = [m for m in vista.get("mensajes") or [] if m.get("de") == "traza"][1:]  # sin el aviso
    texto = "\n\n".join(str(m.get("texto") or "").strip() for m in mensajes if str(m.get("texto") or "").strip())
    return {**resultado, "respuesta": texto or resultado.get("respuesta"), "fase": vista.get("fase")}


def _turno_de_registro(adaptador: kapso.AdaptadorKapso, evento: dict[str, Any], remitente: str, clave: str) -> None:
    """Pasa el mensaje al registro por chat y sale del modo al confirmar el registro."""
    try:
        resultados = procesar_evento_de_adaptador(adaptador, evento, enviar=False)
        resultados = [_aceptar_aviso_previo(adaptador, clave, r) if r.get("fase") == "aviso" else r for r in resultados]
    except RegistroNoDisponible:
        _MODO_KAPSO.pop(clave, None)
        adaptador.enviar_respuesta(remitente, f"{REGISTRO_NO_DISPONIBLE_WA}\n\n{PIE_WHATSAPP}")
        return
    except Exception:
        # Se conserva el modo y el avance: la persona puede reintentar o escribir SALIR.
        adaptador.enviar_respuesta(remitente, f"{ERROR_EN_REGISTRO}\n\n{PIE_REGISTRO}")
        raise
    for r in resultados:
        if not (r.get("procesado") and r.get("respuesta")):
            continue
        if r.get("fase") == "confirmado":
            _MODO_KAPSO.pop(clave, None)
            adaptador.enviar_respuesta(remitente, f"{r['respuesta']}\n\n{REGISTRO_TERMINADO}\n\n{PIE_WHATSAPP}")
        else:
            adaptador.enviar_respuesta(remitente, _con_aceptacion(clave, f"{r['respuesta']}\n\n{PIE_REGISTRO}"))


def atender_kapso(adaptador: kapso.AdaptadorKapso, evento: dict[str, Any]) -> None:
    """Atiende un evento de Kapso con un solo mensaje: Don Dato responde o pasa al registro."""
    from ..asistente import contrato as asistente

    entrantes = adaptador.extraer_entrantes(evento)
    if not entrantes:
        return
    msg = entrantes[0]
    clave = _clave_remitente(msg.remitente, adaptador.secreto_sesion())
    por_voz = bool(msg.audio_id)

    # Un reintento de Kapso no se atiende dos veces, en ningún modo.
    with _MENSAJERIA_LOCK:
        if msg.id_evento in _VISTOS_ASISTENTE or (adaptador.canal, msg.id_evento) in _EVENTOS_MENSAJERIA_VISTOS:
            return
        _VISTOS_ASISTENTE.append(msg.id_evento)

    if not TOPE_WHATSAPP.permitir(clave, MENSAJES_WHATSAPP_POR_HORA) or (
        por_voz and not TOPE_VOZ_WHATSAPP.permitir(clave, NOTAS_WHATSAPP_POR_HORA)
    ):
        adaptador.enviar_respuesta(msg.remitente, DEMASIADOS)
        return

    if _MODO_KAPSO.get(clave) == "registro":
        if msg.texto and _normal(msg.texto) in PALABRAS_SALIR:
            _MODO_KAPSO.pop(clave, None)
            with _MENSAJERIA_LOCK:
                _SESIONES_MENSAJERIA.pop((adaptador.canal, clave), None)
            adaptador.enviar_respuesta(msg.remitente, f"{SALIO_DEL_REGISTRO}\n\n{PIE_WHATSAPP}")
            return
        _turno_de_registro(adaptador, evento, msg.remitente, clave)
        return

    claims = Claims(usuario_id=uuid4(), organizacion_id=None, rol=ROL_COMERCIANTE)
    with datos.sesion(claims) as s:
        texto = msg.texto
        if por_voz:
            try:
                audio = adaptador.descargar_audio(msg.audio_id)
                texto = asistente.transcribir_pregunta(s, audio=audio, tipo_mime=msg.audio_mime, publico=True)["texto"]
            except (kapso.ErrorKapso, ValorInvalido):
                adaptador.enviar_respuesta(msg.remitente, NO_ESCUCHE)
                return

        registrarse = _pide_registro(texto)
        curado = True
        ofertas: list[dict[str, Any]]
        if registrarse:
            parrafos, sugerencias, ofertas = [], [], []
        elif _es_saludo(texto):
            b = asistente.bienvenida(s, pantalla=None, publico=True)
            parrafos = [str(b.get("saludo") or "")]
            sugerencias = list(b.get("sugerencias") or [])
            ofertas = []
        else:
            filtrado = contrato.retirar_sensibles(texto)[: asistente.MAXIMO_CARACTERES]
            r = asistente.responder_en_canal(s, texto=filtrado)
            parrafos = [str(p) for p in r.get("parrafos") or []]
            sugerencias = [] if r.get("entendida") else list(r.get("sugerencias") or [])
            ofertas = list(r.get("ofertas") or [])
            curado = r.get("tema") != "libre"

    if registrarse:  # fuera de la sesión de la pregunta: el registro abre la suya
        with _MENSAJERIA_LOCK:
            _SESIONES_MENSAJERIA.pop((adaptador.canal, clave), None)
        _MODO_KAPSO[clave] = "registro"
        _turno_de_registro(adaptador, evento, msg.remitente, clave)
        return

    adaptador.enviar_respuesta(msg.remitente, _con_aceptacion(clave, _texto_whatsapp(parrafos, sugerencias, ofertas)))
    if por_voz:
        _voz_de(adaptador, msg.remitente, " ".join(parrafos) if curado else VOZ_RESPUESTA_LIBRE)


_KAPSO_EN_ORDEN = threading.Lock()


def _procesar_kapso_en_segundo_plano(adaptador: kapso.AdaptadorKapso, payload: dict[str, Any]) -> None:
    """Procesa la entrega de Kapso después de responder 200 (Kapso reintenta si tarda más de 10 s).

    Las entregas se procesan de a una, como en Telegram, para que un reintento simultáneo del
    mismo mensaje o dos primeros mensajes de la misma persona no se crucen entre hilos. Cada
    mensaje de un lote se procesa aparte: el fallo de uno no deja sin respuesta a los demás.
    Los errores se registran por su tipo, nunca con el teléfono ni el texto de la persona.
    """
    if payload.get("batch") is True or isinstance(payload.get("data"), list):
        eventos = [e for e in payload.get("data") or [] if isinstance(e, dict)]
    else:
        eventos = [payload]
    with _KAPSO_EN_ORDEN:
        for evento in eventos:
            try:
                atender_kapso(adaptador, evento)
            except RegistroNoDisponible:
                log.warning("Kapso: el registro por chat no está disponible; el mensaje no se procesó.")
            except kapso.ErrorKapso as exc:
                log.warning("Kapso: no se pudo entregar la respuesta (%s).", exc)
            except Exception as exc:  # noqa: BLE001 - en segundo plano no hay a quién devolver el error
                log.error("Kapso: fallo al procesar un mensaje entrante (%s).", type(exc).__name__)


@router.post("/kapso/webhook", include_in_schema=False)
async def kapso_recibir(request: Request, response: Response, tareas: BackgroundTasks) -> dict[str, Any]:
    """Recibe eventos de WhatsApp por Kapso verificando `X-Webhook-Signature` (ADR 0023)."""
    response.headers.update(_SIN_CACHE)
    adaptador = kapso.AdaptadorKapso()
    if not adaptador.activo_para_webhook():
        raise HTTPException(status_code=503, detail="Canal Kapso no configurado o inactivo.", headers=_SIN_CACHE)

    cuerpo = await request.body()
    if not adaptador.verificar_webhook(cuerpo, request.headers):
        raise HTTPException(status_code=403, detail="Firma del webhook inválida.", headers=_SIN_CACHE)

    try:
        payload = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE) from None
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Cuerpo JSON inválido.", headers=_SIN_CACHE)

    entrantes = adaptador.extraer_entrantes(payload)
    if entrantes:
        tareas.add_task(_procesar_kapso_en_segundo_plano, adaptador, payload)
    return {"recibidos": len(entrantes)}
