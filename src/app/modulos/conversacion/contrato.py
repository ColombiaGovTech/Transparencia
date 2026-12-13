"""Contrato público del módulo conversacion (issue #23).

Registro del comerciante por chat, con mensajes de texto y de audio, sobre el motor único de
registro (`registro.contrato`, #13). Al confirmar, el registro lo crea
`registro.confirmar_registro_de_canal`; este módulo no escribe tablas de otro.

Reglas que gobiernan el diseño: nada va a un modelo ni al proveedor de voz antes del aviso previo
(CA-8); documento, teléfono y clave nunca van al modelo (regla 5, CA-12); lo que el comerciante
no dijo queda vacío y se pregunta (regla 7); el registro solo existe después de que la persona
confirma y acepta el aviso de tratamiento (CA-5). El audio se procesa en memoria y no se guarda
(CA-9). Los borradores viven en memoria hasta la Parte 2 del #23 (`almacen.py`).
"""

from __future__ import annotations

import uuid
from typing import Any
from uuid import UUID

from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Sesion, ValorInvalido
from . import almacen, capacidades, configuracion, motor
from . import puerta as _puerta

ISSUES = (23,)
CANALES = ("chat", "telegram", "whatsapp")

MENSAJE_SIN_VOZ = "Este chat no recibe audio por ahora. Escriba su respuesta, por favor."
MENSAJE_VOZ_CAIDA = "No pudimos entender su audio por un problema del servicio de voz. Escriba el dato, por favor; lo que ya nos contó sigue aquí."
MENSAJE_AUDIO_VACIO = "No escuchamos nada en el audio. Grábelo de nuevo o escriba su respuesta."


def _contexto() -> motor.Contexto:
    puerta = _puerta.activa()
    voz, extraccion = configuracion.voz(), configuracion.extraccion()
    return motor.Contexto(
        catalogo=puerta.campos(),
        validar=puerta.validar,
        extractor=capacidades.extractor(),
        voz=voz,
        extraccion=extraccion,
        voz_activa=capacidades.transcriptor() is not None,
    )


def _vista(estado: dict[str, Any], ctx: motor.Contexto) -> Fila:
    """Lo que ve el comerciante: nunca la clave; del documento, solo los tres últimos dígitos."""
    campos = estado["campos"]
    pendiente = estado.get("pendiente")
    pregunta = None
    if pendiente:
        tipo = "clave" if pendiente in motor.OCULTOS else "documento" if pendiente in ("tipo_documento", "numero_documento") else "texto"
        opciones: list[dict[str, str]] = []
        if pendiente == "ciudad":
            opciones = [{"codigo": c, "etiqueta": c} for c in ctx.catalogo.get("ciudades", ())]
        elif pendiente == "barrio":
            opciones = [{"codigo": b["codigo"], "etiqueta": b["nombre"]} for b in ctx.catalogo.get("barrios", {}).get(campos.get("ciudad"), ())]
        elif pendiente == "afectaciones":
            opciones = list(ctx.catalogo.get("afectaciones", ()))
        elif pendiente == "tipo_documento":
            opciones = list(ctx.catalogo.get("tipos_documento", ()))
        pregunta = {"campo": pendiente, "etiqueta": motor.ETIQUETAS.get(pendiente, pendiente), "tipo": tipo, "opciones": opciones}
    return {
        "conversacion_id": estado["id"],
        "canal": estado["canal"],
        "fase": estado["fase"],
        "aviso_aceptado": estado["aviso_aceptado"],
        "capacidades": {"voz": estado["usar_voz"], "extraccion": estado["usar_extraccion"]},
        "campos": [
            {"campo": c, "etiqueta": motor.ETIQUETAS[c], "valor": motor.valor_visible(c, campos.get(c), ctx.catalogo, campos)}
            for c in (*motor.ORDEN, "necesidades", "detalle_libre")
            if c != "clave_confirmacion" and (c in ctx.catalogo.get("obligatorios", ()) or campos.get(c))
        ],
        "pregunta": pregunta,
        "mensajes": estado["mensajes"],
        "resultado": estado["resultado"],
        # Texto del aviso de tratamiento, para mostrarlo junto a la aceptación antes de confirmar.
        "aviso_tratamiento": ctx.catalogo.get("aviso_tratamiento") if estado["fase"] in (motor.FASE_RESUMEN, motor.FASE_TRATAMIENTO) else None,
        "actualizado_en": estado["actualizado_en"],
    }


def _cargar(conversacion_id: UUID | str) -> dict[str, Any]:
    estado = almacen.leer(str(conversacion_id))
    if estado is None:
        raise NoEncontrado("La conversación no existe o venció.")
    return estado


# SIMULADO: lo reemplaza el issue #23
def aviso_previo(sesion: Sesion) -> Fila:
    """El aviso previo y qué capacidades están activas, armado desde la configuración (CA-8, CA-13, CA-14)."""
    voz, extraccion = configuracion.voz(), configuracion.extraccion()
    voz_activa = capacidades.transcriptor() is not None
    extraccion_activa = capacidades.extractor() is not None
    return {
        "texto": motor.texto_del_aviso_previo(voz, extraccion, voz_activa=voz_activa, extraccion_activa=extraccion_activa),
        "voz": {"activa": voz_activa, "proveedor": voz.proveedor, "pais": voz.pais},
        "extraccion": {"activa": extraccion_activa, "proveedor": extraccion.proveedor, "pais": extraccion.pais},
    }


# SIMULADO: lo reemplaza el issue #23
def iniciar_conversacion(sesion: Sesion, *, canal: str = "chat") -> Fila:
    """Abre una conversación nueva: su primer mensaje es el aviso previo, antes de procesar nada."""
    if canal not in CANALES:
        raise ValorInvalido("El canal es 'chat', 'telegram' o 'whatsapp'.")
    ctx = _contexto()
    estado = motor.nuevo(str(uuid.uuid4()), canal, ctx)
    almacen.guardar(estado)
    return _vista(estado, ctx)


def _confirmar_si_toca(sesion: Sesion, estado: dict[str, Any], ctx: motor.Contexto, clave: str) -> None:
    if not estado.pop("listo_para_confirmar", False):
        return
    resultado = _puerta.activa().confirmar(sesion, dict(estado["campos"]), canal=estado["canal"], clave_idempotencia=f"{estado['id']}:{clave}")
    _aplicar_resultado(estado, resultado, ctx)


def _aplicar_resultado(estado: dict[str, Any], resultado: dict[str, Any], ctx: motor.Contexto) -> None:
    situacion = resultado.get("estado")
    if situacion in ("creado", "duplicado_idempotente"):
        estado["fase"] = motor.FASE_CONFIRMADO
        estado["resultado"] = {
            "estado": "creado",
            "beneficiario_id": resultado.get("beneficiario_id"),
            "zona_codigo": resultado.get("zona_codigo"),
            "numero_solicitud": resultado.get("numero_solicitud"),
            "qr_codigo": resultado.get("qr_codigo"),
            "qr_emitido": bool(resultado.get("qr_emitido")),
        }
        estado["campos"].pop("clave", None)
        estado["campos"].pop("clave_confirmacion", None)
        motor.agregar(estado, "traza", "Su registro ya está guardado. Gracias por confiar en TRAZA.")
        if resultado.get("numero_solicitud"):
            from ..identidad import contrato as identidad

            numero = identidad.formatear_numero_solicitud(str(resultado["numero_solicitud"]))
            motor.agregar(
                estado, "traza",
                f"Su número de solicitud es {numero}. "
                "Guárdelo para consultar el estado de su apoyo sin crear cuenta.",
            )
        if resultado.get("qr_codigo"):
            motor.agregar(
                estado, "traza",
                f"Su código QR es {resultado['qr_codigo']}. Muéstrelo al entregador cuando reciba el apoyo.",
            )
    elif situacion == "documento_existente":
        estado["fase"] = motor.FASE_RESUMEN
        motor.agregar(estado, "traza", str(resultado.get("mensaje") or "Ya existe un registro con ese documento."))
    else:
        estado["fase"] = motor.FASE_RESUMEN
        errores = resultado.get("errores") or {}
        detalle = " ".join(str(v) for v in errores.values())
        motor.agregar(estado, "traza", f"No pudimos guardar su registro: {detalle or 'faltan datos.'} Revise el dato y confirme otra vez.")


# SIMULADO: lo reemplaza el issue #23
def procesar_mensaje(
    sesion: Sesion,
    *,
    conversacion_id: UUID | None,
    texto: str | None = None,
    audio: bytes | None = None,
    tipo_mime: str | None = None,
    clave_idempotencia: str | None = None,
) -> Fila:
    """Recibe un mensaje del comerciante, de texto o de audio, y devuelve el estado de la conversación.

    Sin `conversacion_id` abre una conversación nueva (su primer mensaje es el aviso previo). Lleva
    texto o audio, no ambos. La respuesta trae el identificador, lo declarado y la siguiente
    pregunta. Repetir con la misma `clave_idempotencia` devuelve la primera respuesta sin
    procesar de nuevo. El registro se crea solo cuando el comerciante confirma y acepta el aviso.
    """
    if (texto is None) == (audio is None):
        raise ValorInvalido("El mensaje lleva texto o audio, no ambos ni ninguno.")
    if conversacion_id is None:
        abierta = iniciar_conversacion(sesion)
        conversacion_id = abierta["conversacion_id"]
    clave = str(conversacion_id)
    with almacen.en_orden(clave):
        previa = almacen.respuesta_previa(clave, clave_idempotencia)
        if previa is not None:
            return previa
        estado = _cargar(conversacion_id)
        ctx = _contexto()
        if audio is not None:
            texto_de_audio = _transcribir(sesion, estado, audio, tipo_mime)
            if texto_de_audio is None:
                almacen.guardar(estado)
                vista = _vista(estado, ctx)
                almacen.recordar_respuesta(clave, clave_idempotencia, vista)
                return vista
            motor.recibir_texto(estado, texto_de_audio, ctx)
        else:
            motor.recibir_texto(estado, str(texto), ctx)
        _confirmar_si_toca(sesion, estado, ctx, clave_idempotencia or str(uuid.uuid4()))
        almacen.guardar(estado)
        vista = _vista(estado, ctx)
        almacen.recordar_respuesta(clave, clave_idempotencia, vista)
        return vista


def _transcribir(sesion: Sesion, estado: dict[str, Any], audio: bytes, tipo_mime: str | None) -> str | None:
    """Transcribe en memoria. Devuelve el texto, o None si el chat ya respondió por qué no (CL-1, CL-2, CA-10)."""
    t = capacidades.transcriptor()
    if t is None or not estado["usar_voz"]:
        motor.agregar(estado, "traza", MENSAJE_SIN_VOZ)
        return None
    try:
        tipo = capacidades.validar_audio(audio, tipo_mime)
        transcripcion = capacidades.transcribir_con_reintentos(t, audio, tipo, configuracion.voz().localizacion)
    except capacidades.AudioNoAdmitido as exc:
        motor.agregar(estado, "traza", str(exc))
        return None
    except capacidades.FalloDelProveedor:
        motor.agregar(estado, "traza", MENSAJE_VOZ_CAIDA)
        return None
    # El hecho de la transcripción queda en la auditoría, sin su contenido (CA-9).
    sesion.repo("conversacion").auditar(
        "conversacion.transcripcion", "conversacion", estado["id"],
        {"proveedor": t.proveedor, "duracion_segundos": transcripcion.duracion_segundos},
    )
    if not transcripcion.texto.strip():
        motor.agregar(estado, "traza", MENSAJE_AUDIO_VACIO)
        return None
    return transcripcion.texto


# SIMULADO: lo reemplaza el issue #23
def responder_aviso(sesion: Sesion, *, conversacion_id: UUID, acepta: bool) -> Fila:
    """Registra si la persona acepta el aviso previo. Si no acepta, sigue campo por campo sin asistentes (CL-11)."""
    with almacen.en_orden(str(conversacion_id)):
        estado = _cargar(conversacion_id)
        ctx = _contexto()
        motor.responder_aviso(estado, acepta, ctx)
        almacen.guardar(estado)
        return _vista(estado, ctx)


# SIMULADO: lo reemplaza el issue #23
def corregir_campo(sesion: Sesion, *, conversacion_id: UUID, campo: str, valor: str) -> Fila:
    """Fija o corrige un campo con su control propio (clave, documento o el botón Corregir); vuelve al resumen (CA-4)."""
    with almacen.en_orden(str(conversacion_id)):
        estado = _cargar(conversacion_id)
        ctx = _contexto()
        try:
            motor.fijar_campo(estado, campo, valor, ctx)
        except ValueError as exc:
            raise ValorInvalido(str(exc)) from None
        almacen.guardar(estado)
        return _vista(estado, ctx)


# SIMULADO: lo reemplaza el issue #23
def confirmar(sesion: Sesion, *, conversacion_id: UUID, acepta_tratamiento: bool, clave_idempotencia: str) -> Fila:
    """Confirma el resumen con el aviso de tratamiento aceptado y crea el registro por el motor único (CA-5)."""
    if acepta_tratamiento is not True:
        raise ValorInvalido("Nada se guarda sin que el comerciante acepte el aviso de tratamiento de sus datos.")
    with almacen.en_orden(str(conversacion_id)):
        estado = _cargar(conversacion_id)
        ctx = _contexto()
        if estado["fase"] == motor.FASE_CONFIRMADO:
            return _vista(estado, ctx)
        if estado["fase"] not in (motor.FASE_RESUMEN, motor.FASE_TRATAMIENTO):
            raise Conflicto("Todavía faltan datos: complete el resumen antes de confirmar.")
        estado["listo_para_confirmar"] = True
        _confirmar_si_toca(sesion, estado, ctx, clave_idempotencia)
        almacen.guardar(estado)
        return _vista(estado, ctx)


# SIMULADO: lo reemplaza el issue #23
def obtener_conversacion(sesion: Sesion, conversacion_id: UUID) -> Fila | None:
    """La conversación con su estado y sus datos declarados, o None si no existe o venció."""
    estado = almacen.leer(str(conversacion_id))
    return _vista(estado, _contexto()) if estado is not None else None


# ------------------------------------------------------------------ capacidades para otros módulos (Don Dato, ADR 0015)

def voz_disponible() -> bool:
    """True si hay un proveedor de transcripción registrado (sin llave, la voz queda apagada)."""
    return capacidades.transcriptor() is not None


def aviso_de_voz() -> str:
    """Aviso previo a la primera nota de voz fuera del registro: adónde viaja el audio y que no se guarda."""
    voz = configuracion.voz()
    return (
        f"Si quiere hablar, toque el micrófono y hable con calma. Su voz se envía a {voz.proveedor}, "
        f"que la convierte en texto en {voz.pais} y no la conserva después de transcribirla (ADR 0005). "
        "TRAZA tampoco guarda el audio. No diga su documento, su celular ni su clave. "
        "Hablar es opcional: si prefiere, escriba su pregunta."
    )


def voz_de_salida_disponible() -> bool:
    """True si hay un proveedor de texto a voz registrado (la misma llave de la transcripción)."""
    return capacidades.sintetizador() is not None


def sintetizar_voz(texto: str) -> bytes:
    """Audio MP3 del texto con la voz configurada (ADR 0015). Recibe solo texto curado, nunca datos de una persona.

    Lanza ValorInvalido si la voz de salida está apagada o el proveedor falla.
    """
    s = capacidades.sintetizador()
    if s is None:
        raise ValorInvalido("La voz de Don Dato no está disponible. La respuesta sigue escrita.")
    try:
        return s.sintetizar(texto)
    except capacidades.FalloDelProveedor:
        raise ValorInvalido("No pudimos generar la voz. La respuesta sigue escrita.") from None


def retirar_sensibles(texto: str) -> str:
    """El texto sin documento, celular ni clave (regla 5), con el mismo filtro del registro."""
    from . import filtro

    return filtro.retirar_sensibles(texto).texto


def respuesta_libre_disponible() -> bool:
    """True si Don Dato puede responder preguntas libres con el proveedor de lenguaje configurado."""
    extractor = capacidades.extractor()
    return callable(getattr(extractor, "responder", None))


def responder_don_dato(texto: str, *, contexto: str) -> str | None:
    """Respuesta libre de Don Dato con el mismo proveedor y la misma llave del chat.

    Recibe solo texto ya filtrado por quien llama. Devuelve None si no hay proveedor o si el
    proveedor falla: Don Dato sigue con sus ayudas curadas y no inventa una respuesta.
    """
    extractor = capacidades.extractor()
    responder = getattr(extractor, "responder", None)
    if not callable(responder):
        return None
    try:
        respuesta = responder(texto, contexto)
    except capacidades.FalloDelProveedor:
        return None
    limpio = (respuesta or "").strip()
    return limpio or None


def transcribir_nota(sesion: Sesion, audio: bytes, tipo_mime: str | None, *, origen: str) -> str:
    """Transcribe una nota de voz en memoria con el proveedor configurado (ADR 0005) y devuelve el texto.

    Lanza ValorInvalido con un texto para la persona si la voz está apagada, el audio no se
    admite, el proveedor falla o no se entendió nada. El audio no se guarda; la auditoría
    registra el hecho, sin contenido.
    """
    t = capacidades.transcriptor()
    if t is None:
        raise ValorInvalido(MENSAJE_SIN_VOZ)
    try:
        tipo = capacidades.validar_audio(audio, tipo_mime)
        transcripcion = capacidades.transcribir_con_reintentos(t, audio, tipo, configuracion.voz().localizacion)
    except capacidades.AudioNoAdmitido as exc:
        raise ValorInvalido(str(exc)) from None
    except capacidades.FalloDelProveedor:
        raise ValorInvalido(MENSAJE_VOZ_CAIDA) from None
    sesion.repo("conversacion").auditar(
        "conversacion.transcripcion", "conversacion", origen,
        {"proveedor": t.proveedor, "duracion_segundos": transcripcion.duracion_segundos},
    )
    if not transcripcion.texto.strip():
        raise ValorInvalido(MENSAJE_AUDIO_VACIO)
    return transcripcion.texto
