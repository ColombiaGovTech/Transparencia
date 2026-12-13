"""Motor del chat de registro: estado de la conversación y siguiente paso (issue #23).

Funciones puras sobre un diccionario de estado: no hablan HTTP, no abren la base y no llaman a
nadie que no reciban en el `Contexto`. El contrato del módulo guarda el estado y lo expone.

Recorrido: aviso previo -> recogiendo -> resumen -> aviso de tratamiento -> confirmado.

- Antes de aceptar el aviso previo nada va a un modelo ni al proveedor de voz (CA-8, CA-24, CL-11).
- Documento, teléfono y clave nunca van al modelo: el filtro los retira (CA-12). El teléfono hallado
  se propone en el resumen; documento y clave se piden en su propio campo.
- Se pregunta solo por lo obligatorio que falta, según el motor del registro (CA-2); lo que el
  comerciante no dijo queda vacío y se pregunta, no se supone (CA-3).
- El resumen se corrige escribiendo y vuelve a pedir confirmación (CA-4).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from . import interpretar
from .capacidades import Extractor, FalloDelProveedor
from .configuracion import Proveedor
from .filtro import retirar_sensibles

FASE_AVISO = "aviso"
FASE_RECOGIENDO = "recogiendo"
FASE_RESUMEN = "resumen"
FASE_TRATAMIENTO = "tratamiento"
FASE_CONFIRMADO = "confirmado"

ORDEN = ("nombre", "nombre_negocio", "ciudad", "barrio", "direccion", "afectaciones", "telefono", "clave", "clave_confirmacion", "tipo_documento", "numero_documento")
SENSIBLES = frozenset({"telefono", "clave", "clave_confirmacion", "numero_documento", "tipo_documento"})
OCULTOS = frozenset({"clave", "clave_confirmacion"})
MAXIMO_MENSAJES = 60

ETIQUETAS = {
    "nombre": "Nombre",
    "nombre_negocio": "Negocio",
    "ciudad": "Ciudad",
    "barrio": "Barrio",
    "direccion": "Dirección",
    "afectaciones": "Afectaciones",
    "necesidades": "Necesidades",
    "detalle_libre": "Detalle",
    "telefono": "Teléfono",
    "tipo_documento": "Tipo de documento",
    "numero_documento": "Número de documento",
    "clave": "Clave",
    "clave_confirmacion": "Confirmación de la clave",
}

PREGUNTAS = {
    "nombre": "¿Cómo se llama usted?",
    "nombre_negocio": "¿Cómo se llama su negocio?",
    "ciudad": "¿En qué ciudad está su negocio? Puede ser Cali, Pereira o Manizales.",
    "barrio": "¿En qué barrio está su negocio?",
    "direccion": "¿Cuál es la dirección de su negocio?",
    "afectaciones": "¿Qué le pasó a su negocio con el sismo? Puede contar varias cosas.",
    "telefono": "¿A qué número de celular podemos contactarlo?",
    "clave": "Cree una clave de 6 dígitos para entrar después a TRAZA. Escríbala solo con números.",
    "clave_confirmacion": "Escriba otra vez la misma clave de 6 dígitos.",
    "tipo_documento": "¿Qué tipo de documento tiene? Escriba CC, CE, TI, PA o PPT.",
    "numero_documento": "Escriba el número de su documento, solo los dígitos.",
}

# Estilo EASD100: comunicación cercana, clara y directa. Frases cortas, una idea por
# frase, segunda persona formal, sin tecnicismos y sin culpar a la persona.
MENSAJE_SENSIBLE_RETIRADO = (
    "Por su seguridad, el documento y la clave no se toman de un mensaje suelto. "
    "Se los pediré en un paso aparte."
)
MENSAJE_EXTRACCION_CAIDA = (
    "No pudimos usar el asistente en este momento. No se preocupe: seguimos paso a paso "
    "y lo que ya nos contó no se pierde."
)
MENSAJE_BIENVENIDA_IA = (
    "Cuéntenos con sus palabras qué pasó con su negocio. Puede incluir su nombre, el nombre del negocio, "
    "la ciudad, el barrio, la dirección y qué le pasó con el sismo. Si prefiere, vamos paso a paso."
)
MENSAJE_RESUMEN_FINAL = (
    "Revise sus datos con calma. Si todo está bien, escriba «confirmar». "
    "Si algo no está bien, dígame qué quiere cambiar."
)
MENSAJE_TRATAMIENTO_CLARO = (
    "Antes de guardar, queremos ser claros con usted:\n"
    "• Usamos sus datos solo para gestionar su apoyo después del sismo.\n"
    "• Su documento no se guarda completo: guardamos un código que no permite devolverlo a su número.\n"
    "• Su teléfono se guarda protegido y nunca se publica.\n"
    "• El observatorio público solo muestra cifras por zona, sin nombres ni datos personales.\n"
    "• Usted decide. Si dice que no, no guardamos su registro."
)
MENSAJE_PEDIR_TRATAMIENTO = (
    "¿Está de acuerdo con que guardemos sus datos para gestionar su apoyo? "
    "Responda «sí» si está de acuerdo, o «no» si prefiere no guardarlos."
)
MENSAJE_SIN_GUARDAR = (
    "Entendido. No guardamos nada. Sus respuestas siguen aquí, sin guardar. "
    "Si cambia de opinión, escriba «confirmar» cuando quiera."
)
MENSAJE_AVISO_PENDIENTE = (
    "Para continuar necesitamos su respuesta. Escriba «sí» si acepta, o «no» si no acepta."
)
MENSAJE_CORREGIR_SIN_IA = (
    "Para corregir un dato, escriba el nombre del campo y el nuevo valor. Por ejemplo: «ciudad Pereira»."
)
MENSAJE_TEXTO_GUARDADO = (
    "Guardé su mensaje. Para leerlo necesito su permiso: responda «sí» o «no»."
)


@dataclass(frozen=True)
class Contexto:
    """Lo que el motor necesita del mundo, inyectado por el contrato."""

    catalogo: Mapping[str, Any]
    validar: Callable[[dict[str, Any]], dict[str, str]]
    extractor: Extractor | None
    voz: Proveedor
    extraccion: Proveedor
    voz_activa: bool


def ahora() -> str:
    return datetime.now(UTC).isoformat()


def texto_del_aviso_previo(voz: Proveedor, extraccion: Proveedor, *, voz_activa: bool, extraccion_activa: bool) -> str:
    """El aviso previo sale de los proveedores configurados (CA-8).

    Se escribe en estilo EASD100: primero el beneficio, luego qué pasa con los datos,
    después la salida fácil y al final una pregunta con dos respuestas claras.
    """
    partes = ["Le ayudo a registrarse."]
    if extraccion_activa:
        partes.append(f"Lo que escriba lo procesa {extraccion.proveedor}.")
    if voz_activa:
        partes.append(
            f"Si manda nota de voz, {voz.proveedor} la pasa a texto; TRAZA no guarda el audio."
        )
    else:
        partes.append("Este chat no recibe audio: escriba, por favor.")
    partes.append("Documento, teléfono y clave no se envían.")
    if extraccion_activa or voz_activa:
        partes.append("¿Seguimos? Responda «sí» o «no». O escriba campo por campo.")
    else:
        partes.append("Puede escribir campo por campo.")
    return " ".join(partes)


def agregar(estado: dict[str, Any], de: str, texto: str) -> None:
    estado["mensajes"].append({"de": de, "texto": texto, "en": ahora()})
    del estado["mensajes"][:-MAXIMO_MENSAJES]
    estado["actualizado_en"] = ahora()


def nuevo(conversacion_id: str, canal: str, ctx: Contexto) -> dict[str, Any]:
    ia_posible = ctx.extractor is not None or ctx.voz_activa
    estado: dict[str, Any] = {
        "id": conversacion_id,
        "canal": canal,
        "fase": FASE_AVISO if ia_posible else FASE_RECOGIENDO,
        "aviso_aceptado": None if ia_posible else False,
        "usar_extraccion": False,
        "usar_voz": False,
        "campos": {},
        "pendiente": None,
        "error_pendiente": None,
        "mensajes": [],
        "resultado": None,
        "creado_en": ahora(),
        "actualizado_en": ahora(),
    }
    aviso = texto_del_aviso_previo(ctx.voz, ctx.extraccion, voz_activa=ctx.voz_activa, extraccion_activa=ctx.extractor is not None)
    agregar(estado, "traza", aviso)
    if not ia_posible:
        _avanzar(estado, ctx)
    return estado


def responder_aviso(estado: dict[str, Any], acepta: bool, ctx: Contexto) -> dict[str, Any]:
    if estado["fase"] != FASE_AVISO:
        return estado
    estado["aviso_aceptado"] = bool(acepta)
    estado["usar_extraccion"] = bool(acepta) and ctx.extractor is not None
    estado["usar_voz"] = bool(acepta) and ctx.voz_activa
    estado["fase"] = FASE_RECOGIENDO
    if not acepta:
        agregar(estado, "traza", "Entendido: seguimos campo por campo, sin asistentes.")
    guardado = estado.pop("texto_guardado", None)
    if estado["usar_extraccion"]:
        agregar(estado, "traza", MENSAJE_BIENVENIDA_IA)
    if guardado:
        # Lo que la persona contó antes de aceptar no se pierde: se lee ahora, con su permiso.
        return recibir_texto(estado, guardado, ctx, loguear=False)
    if not estado["usar_extraccion"]:
        _avanzar(estado, ctx)
    return estado


# ------------------------------------------------------------------ lectura de una respuesta

def _leer_campo(campo: str, texto: str, estado: dict[str, Any], ctx: Contexto) -> Any:
    cat = ctx.catalogo
    if campo == "ciudad":
        return interpretar.ciudad(texto, cat.get("ciudades", ()))
    if campo == "barrio":
        ciudad = estado["campos"].get("ciudad")
        barrios = cat.get("barrios", {}).get(ciudad, ()) if ciudad else ()
        elegido = interpretar.por_numero(texto, barrios)
        if elegido:
            return elegido["codigo"]
        return interpretar.barrio(texto, barrios) if ciudad else None
    if campo == "afectaciones":
        return interpretar.afectaciones(texto, cat.get("afectaciones", ())) or None
    if campo == "necesidades":
        return interpretar.necesidades(texto, cat.get("necesidades", ())) or None
    if campo in ("telefono", "numero_documento"):
        return interpretar.solo_cifras(texto) or None
    if campo in ("clave", "clave_confirmacion"):
        return interpretar.solo_cifras(texto) or None
    if campo == "tipo_documento":
        tipo, _ = interpretar.documento(texto, cat.get("tipos_documento", ()))
        return tipo
    return interpretar.texto_libre(texto, 500 if campo == "detalle_libre" else 150)


def _fijar(estado: dict[str, Any], campo: str, valor: Any) -> None:
    if valor in (None, "", []):
        return
    estado["campos"][campo] = valor
    if campo == "ciudad":
        # Un barrio de otra ciudad deja de valer: se vuelve a preguntar.
        barrio = estado["campos"].get("barrio")
        if barrio and estado.get("_ciudad_del_barrio") not in (None, valor):
            estado["campos"].pop("barrio", None)
    if campo == "barrio":
        estado["_ciudad_del_barrio"] = estado["campos"].get("ciudad")


def _mensaje_del_comerciante(campo_pendiente: str | None, texto: str) -> str:
    """Lo que queda guardado del mensaje: nunca la clave ni el documento completo."""
    if campo_pendiente in OCULTOS:
        return "••••••"
    if campo_pendiente == "numero_documento":
        return valor_visible("numero_documento", interpretar.solo_cifras(texto) or texto, {}, {})
    if campo_pendiente == "telefono":
        return texto
    return retirar_sensibles(texto).texto


def recibir_texto(estado: dict[str, Any], texto: str, ctx: Contexto, *, loguear: bool = True) -> dict[str, Any]:
    """Procesa un mensaje de texto (o la transcripción de un audio) y deja la siguiente pregunta."""
    texto = (texto or "").strip()
    fase = estado["fase"]
    pendiente = estado.get("pendiente")
    if loguear:
        agregar(estado, "comerciante", _mensaje_del_comerciante(pendiente if fase == FASE_RECOGIENDO else None, texto))

    if fase == FASE_CONFIRMADO:
        agregar(estado, "traza", "Su registro ya está guardado. Gracias por confiar en TRAZA.")
        return estado
    if fase == FASE_AVISO:
        if interpretar.es_aceptacion(texto) or interpretar.es_negacion(texto):
            return responder_aviso(estado, interpretar.es_aceptacion(texto), ctx)
        # Texto libre antes del permiso: se guarda y se lee cuando la persona acepte, sin repetir la pregunta.
        previo = estado.get("texto_guardado")
        estado["texto_guardado"] = f"{previo} {texto}".strip()[:1000] if previo else texto[:1000]
        if not previo:
            agregar(estado, "traza", MENSAJE_TEXTO_GUARDADO)
        return estado
    if fase == FASE_TRATAMIENTO:
        if interpretar.es_aceptacion(texto):
            estado["listo_para_confirmar"] = True
            return estado
        estado["fase"] = FASE_RESUMEN
        agregar(estado, "traza", MENSAJE_SIN_GUARDAR)
        return estado
    if fase == FASE_RESUMEN and interpretar.es_afirmacion(texto):
        estado["fase"] = FASE_TRATAMIENTO
        aviso = ctx.catalogo.get("aviso_tratamiento", {}).get("texto", "")
        mensaje = f"{MENSAJE_TRATAMIENTO_CLARO}\n\nEste es el aviso completo:\n{aviso}\n\n{MENSAJE_PEDIR_TRATAMIENTO}"
        agregar(estado, "traza", mensaje.strip())
        return estado

    corrigiendo = fase == FASE_RESUMEN
    if pendiente == "tipo_documento" and not corrigiendo:
        # En Telegram o WhatsApp no hay un campo aparte: la persona suele escribir
        # "CC 12345678" en un solo mensaje. Se toman los dos datos si vienen.
        tipo, numero = interpretar.documento(texto, ctx.catalogo.get("tipos_documento", ()))
        if tipo:
            _fijar(estado, "tipo_documento", tipo)
        if numero:
            _fijar(estado, "numero_documento", numero)
        if not (tipo or numero):
            estado["error_pendiente"] = "No entendimos el tipo de documento. Escriba CC, CE, TI, PA o PPT."
        _avanzar(estado, ctx)
        return estado
    if pendiente in SENSIBLES and not corrigiendo:
        _fijar(estado, pendiente, _leer_campo(pendiente, texto, estado, ctx))
    else:
        filtrado = retirar_sensibles(texto)
        if filtrado.telefono and not estado["campos"].get("telefono"):
            _fijar(estado, "telefono", filtrado.telefono)  # se propone; el comerciante lo confirma en el resumen
        if filtrado.anunciado:
            agregar(estado, "traza", MENSAJE_SENSIBLE_RETIRADO)
        sugeridas: dict[str, Any] = {}
        por_reglas = {} if corrigiendo else _leer_todo_por_reglas(filtrado.texto, estado, ctx)
        if estado["usar_extraccion"] and ctx.extractor is not None:
            try:
                extraccion = ctx.extractor.extraer(filtrado.texto, ctx.catalogo)
                del_modelo = interpretar.sugerencias_validas(extraccion.campos, ctx.catalogo, estado["campos"].get("ciudad"))
                sugeridas = {**por_reglas, **del_modelo}
                estado["inference_geo"] = extraccion.inference_geo
            except FalloDelProveedor:
                estado["usar_extraccion"] = False
                agregar(estado, "traza", MENSAJE_EXTRACCION_CAIDA)
                sugeridas = por_reglas
        elif corrigiendo:
            sugeridas = _correccion_por_reglas(filtrado.texto, estado, ctx)
            if not sugeridas:
                agregar(estado, "traza", MENSAJE_CORREGIR_SIN_IA)
        else:
            sugeridas = por_reglas
        # Ciudad antes que barrio: el barrio se valida contra la ciudad.
        for campo in sorted(sugeridas, key=lambda c: (c != "ciudad", c)):
            if corrigiendo or not estado["campos"].get(campo):
                _fijar(estado, campo, sugeridas[campo])
        if pendiente and not corrigiendo and pendiente not in sugeridas and not estado["campos"].get(pendiente):
            valor = _leer_campo(pendiente, filtrado.texto, estado, ctx)
            repeticiones = estado.get("repeticiones", {})
            if pendiente in ("nombre", "nombre_negocio") and len(filtrado.texto) > 80 and repeticiones.get(pendiente, 0) < 2:
                # Un párrafo no es un nombre: se guarda como detalle y se pide solo el nombre.
                _fijar(estado, "detalle_libre", interpretar.texto_libre(filtrado.texto, 500))
                estado["error_pendiente"] = "Escriba solo el nombre, sin la historia."
                valor = None
            _fijar(estado, pendiente, valor)
    _avanzar(estado, ctx)
    return estado


def _leer_todo_por_reglas(texto: str, estado: dict[str, Any], ctx: Contexto) -> dict[str, Any]:
    """Sin extracción, de un párrafo se toman los datos de catálogo que aparezcan.

    Así el comerciante puede contar todo de una vez aunque el modelo esté apagado: la ciudad, el
    barrio, las afectaciones y las necesidades se reconocen por sus nombres y sinónimos.
    """
    campos = estado["campos"]
    hallados: dict[str, Any] = {}
    if not campos.get("ciudad"):
        ciudad = interpretar.ciudad(texto, ctx.catalogo.get("ciudades", ()))
        if ciudad:
            hallados["ciudad"] = ciudad
    destino = hallados.get("ciudad") or campos.get("ciudad")
    if destino and not campos.get("barrio"):
        barrio = interpretar.barrio(texto, ctx.catalogo.get("barrios", {}).get(destino, ()))
        if barrio:
            hallados["barrio"] = barrio
    if not campos.get("afectaciones"):
        afectaciones = interpretar.afectaciones(texto, ctx.catalogo.get("afectaciones", ()))
        if afectaciones:
            hallados["afectaciones"] = afectaciones
    if not campos.get("necesidades"):
        necesidades = interpretar.necesidades(texto, ctx.catalogo.get("necesidades", ()))
        if necesidades:
            hallados["necesidades"] = necesidades
    return hallados


def _correccion_por_reglas(texto: str, estado: dict[str, Any], ctx: Contexto) -> dict[str, Any]:
    """Sin extracción, "ciudad Pereira" o "barrio: San Antonio" corrigen ese campo."""
    t = interpretar.normalizar(texto)
    for campo, etiqueta in sorted(ETIQUETAS.items(), key=lambda par: -len(par[1])):
        if campo in OCULTOS | {"numero_documento", "tipo_documento"}:
            continue
        clave = interpretar.normalizar(etiqueta)
        if t.startswith(clave + " ") or t.startswith(clave + ":"):
            resto = texto.strip()[len(etiqueta):].lstrip(" :")
            valor = _leer_campo(campo, resto, estado, ctx)
            return {campo: valor} if valor not in (None, "", []) else {}
    return {}


def fijar_campo(estado: dict[str, Any], campo: str, valor: str, ctx: Contexto) -> dict[str, Any]:
    """Corrección con el control del campo (botón Corregir, campo de clave o de documento)."""
    if campo not in ETIQUETAS:
        raise ValueError(f"Campo desconocido: {campo}.")
    if estado["fase"] in (FASE_AVISO, FASE_CONFIRMADO):
        return estado
    leido = _leer_campo(campo, valor, estado, ctx)
    if leido in (None, "", []):
        estado["error_pendiente"] = f"No entendimos ese valor para {ETIQUETAS[campo].lower()}. Intente de nuevo."
    else:
        _fijar(estado, campo, leido)
    agregar(estado, "comerciante", "••••••" if campo in OCULTOS else f"{ETIQUETAS[campo]}: {_mensaje_del_comerciante(campo, valor)}")
    if estado["fase"] == FASE_TRATAMIENTO:
        estado["fase"] = FASE_RESUMEN
    _avanzar(estado, ctx)
    return estado


# ------------------------------------------------------------------ siguiente pregunta o resumen

def _siguiente(estado: dict[str, Any], errores: Mapping[str, str]) -> tuple[str | None, str | None]:
    campos = estado["campos"]
    for campo in ORDEN:
        if campo == "clave_confirmacion":
            if "clave" in errores and campos.get("clave") and not campos.get("clave_confirmacion"):
                return "clave_confirmacion", None
            continue
        if campo == "clave" and "clave" in errores:
            if campos.get("clave") and campos.get("clave_confirmacion"):
                # Las dos están y el motor las rechaza: se piden de nuevo, con su motivo.
                motivo = errores["clave"]
                campos.pop("clave", None)
                campos.pop("clave_confirmacion", None)
                return "clave", motivo
            if not campos.get("clave"):
                return "clave", None
            continue
        if campo in errores:
            return campo, errores[campo] if campos.get(campo) else None
    # El beneficiario exige documento (la base guarda solo el seudónimo). El
    # contrato lo marca opcional para no bloquear canales antiguos, pero el
    # motor lo pide antes del resumen: sin él, la confirmación no puede guardar.
    if not campos.get("tipo_documento"):
        return "tipo_documento", None
    if not campos.get("numero_documento"):
        return "numero_documento", None
    # En WhatsApp y Telegram, la clave es lo que le permite volver a entrar con su teléfono.
    # En el chat del formulario la pide el formulario web, que es su canal de acceso.
    if estado.get("canal") != "chat" and not campos.get("clave"):
        return "clave", None
    if estado.get("canal") != "chat" and not campos.get("clave_confirmacion"):
        return "clave_confirmacion", None
    return None, None


def _avanzar(estado: dict[str, Any], ctx: Contexto) -> None:
    errores = ctx.validar(dict(estado["campos"]))
    campo, motivo = _siguiente(estado, errores)
    motivo = motivo or estado.pop("error_pendiente", None)
    estado["error_pendiente"] = None
    if campo is None:
        estado["pendiente"] = None
        if estado["fase"] in (FASE_RECOGIENDO, FASE_RESUMEN):
            estado["fase"] = FASE_RESUMEN
            agregar(estado, "traza", f"{resumen_en_texto(estado, ctx)} {MENSAJE_RESUMEN_FINAL}")
        return
    if estado["fase"] == FASE_RESUMEN:
        estado["fase"] = FASE_RECOGIENDO
    estado["pendiente"] = campo
    pregunta = PREGUNTAS.get(campo, f"Falta {ETIQUETAS.get(campo, campo).lower()}.")
    repeticiones = estado.setdefault("repeticiones", {})
    repeticiones[campo] = repeticiones.get(campo, 0) + 1
    if campo == "barrio":
        barrios = ctx.catalogo.get("barrios", {}).get(estado["campos"].get("ciudad"), ())
        if barrios:
            lista = " ".join(f"{i}. {b['nombre']}." for i, b in enumerate(barrios, 1))
            pregunta = f"{pregunta} Escriba el número de la lista: {lista}"
            if repeticiones[campo] >= 2:
                pregunta += " Si no ve su barrio, elija el más cercano; luego lo corregimos."
    elif campo == "afectaciones" and repeticiones[campo] >= 2:
        pregunta += " Puede ser: local destruido, inventario perdido, equipos dañados o pérdida de ingresos."
    elif campo == "ciudad" and repeticiones[campo] >= 2:
        pregunta += " Escriba una sola: Cali, Pereira o Manizales."
    agregar(estado, "traza", f"{motivo} {pregunta}" if motivo else pregunta)


def valor_visible(campo: str, valor: Any, catalogo: Mapping[str, Any], campos: Mapping[str, Any]) -> str:
    if valor in (None, "", []):
        return "sin dato"
    if campo in OCULTOS:
        return "••••••"
    if campo == "numero_documento":
        texto = str(valor)
        return f"terminado en {texto[-3:]}" if len(texto) > 3 else "••••"
    if campo == "barrio":
        for b in catalogo.get("barrios", {}).get(campos.get("ciudad"), ()):
            if b["codigo"] == valor:
                return b["nombre"]
    if campo in ("afectaciones", "necesidades"):
        etiquetas = {i["codigo"]: i.get("etiqueta", i["codigo"]) for i in catalogo.get(campo, ())}
        return ", ".join(etiquetas.get(v, v) for v in valor)
    return str(valor)


def resumen_en_texto(estado: dict[str, Any], ctx: Contexto) -> str:
    campos = estado["campos"]
    lineas = [f"{ETIQUETAS[c]}: {valor_visible(c, campos.get(c), ctx.catalogo, campos)}." for c in ORDEN if c in ctx.catalogo.get("obligatorios", ORDEN) or campos.get(c)]
    lineas = [linea for linea in lineas if not linea.startswith(ETIQUETAS["clave_confirmacion"])]
    for c in ("necesidades", "detalle_libre"):
        if campos.get(c):
            lineas.append(f"{ETIQUETAS[c]}: {valor_visible(c, campos[c], ctx.catalogo, campos)}.")
    return "Este es su resumen. " + " ".join(lineas)
