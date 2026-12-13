"""Contrato público del módulo asistente: Don Dato (ADR 0015).

Don Dato responde una pregunta de texto según la pantalla y el rol de la sesión, con las ayudas
curadas de `ayudas.py` y las ofertas del puerto de `ofertas.py`. Reglas del diseño:

- El texto pasa primero por el filtro del registro: documento, celular y clave se retiran
  (regla 5). No se guarda la pregunta ni la respuesta.
- Primero responden las ayudas curadas de `ayudas.py`; si ninguna coincide, Don Dato puede
  usar el mismo proveedor de lenguaje del chat (si tiene llave) con un texto ya filtrado.
  Sin llave, o si el proveedor falla, se dice que no hay respuesta y se sugieren preguntas.
- Don Dato no crea, cambia ni anula datos. Puede proponer ir a otra pantalla (`ir_a`).
- La respuesta es canal-neutra: un adaptador (Telegram, WhatsApp) puede usar `responder`.
"""

from __future__ import annotations

import uuid
from typing import Any
from uuid import UUID

from ...nucleo.claims import ROL_COMERCIANTE
from ...nucleo.datos.protocolo import Fila, NoEncontrado, Prohibido, Sesion, ValorInvalido
from ..conversacion import contrato as conversacion
from ..entregas import contrato as entregas
from ..identidad import contrato as identidad
from ..registro import contrato as registro
from . import ayudas, ofertas

ISSUES: tuple[int, ...] = ()
MAXIMO_CARACTERES = 500
MAXIMO_OFERTAS = 6

NO_ENTENDI = "No tengo una respuesta para eso en esta pantalla. Pruebe con una de estas preguntas o escríbala de otra forma."
AVISO_RETIRADO = "Retiré de su mensaje un número que parecía un documento, un celular o una clave. No hace falta que me los diga."


NO_ENTENDI_CANAL = "No tengo una respuesta para eso. Pruebe con una de estas preguntas o escríbala de otra forma."
NO_ATIENDE = "Don Dato atiende al negocio afectado y a la ciudadanía. En las pantallas de trabajo no está disponible."
ESTADOS_LEGIBLES = {  # los mismos nombres de la interfaz (frontend/src/comun/estados-entrega.js)
    "programada": "Programada", "asignada": "Asignada", "en_camino": "En camino",
    "reportada": "Reportada como entregada", "confirmada": "Confirmada por beneficiario", "observada": "Observada",
}


def _rol(sesion: Sesion, publico: bool) -> str:
    """Rol para elegir la ayuda. Don Dato no atiende al entregador ni a la entidad (flujo, sección del asistente)."""
    if publico:
        return ayudas.PUBLICO
    rol = str(sesion.claims.rol or "")
    if rol != ROL_COMERCIANTE:
        raise Prohibido(NO_ATIENDE)
    return rol


def capacidades() -> Fila:
    """Qué puede hacer Don Dato en esta instalación: voz de entrada con su aviso previo y voz de salida."""
    voz = conversacion.voz_disponible()
    return {
        "voz_entrada": voz, "aviso_voz": conversacion.aviso_de_voz() if voz else None,
        "voz_salida": conversacion.voz_de_salida_disponible(),
        "respuesta_libre": conversacion.respuesta_libre_disponible(),
    }


def bienvenida(sesion: Sesion, *, pantalla: str | None, publico: bool = False) -> Fila:
    """Saludo y preguntas sugeridas de la pantalla (CA-1)."""
    try:
        rol = _rol(sesion, publico)
    except Prohibido:
        return {"disponible": False, "motivo": NO_ATIENDE}  # la interfaz no muestra a Don Dato
    p = ayudas.pantalla_para(pantalla, rol)
    return {
        "disponible": True, "pantalla": p.ruta, "nombre_pantalla": p.nombre, "saludo": p.saludo,
        "sugerencias": ayudas.sugeridas(p, rol), **capacidades(),
    }


def _negocios_propios(sesion: Sesion) -> list[str]:
    """Negocios del comerciante de la sesión, por los contratos de identidad y registro."""
    usuario = str(sesion.claims.usuario_id)
    propios = [b for b in identidad.listar_beneficiarios(sesion) if str(b.get("usuario_id")) == usuario]
    negocios: list[str] = []
    for b in propios:
        negocios += [str(n["id"]) for n in registro.listar_negocios(sesion, UUID(str(b["id"])))]
    return negocios


def _catalogo(sesion: Sesion) -> dict[str, dict[str, Any]]:
    return {o["codigo"]: o for o in (ofertas.publica(x) for x in ofertas.activa().listar_ofertas(sesion, {})) if o["codigo"]}


def _ofertas_catalogo(sesion: Sesion) -> tuple[list[dict[str, Any]], str]:
    lista = list(_catalogo(sesion).values())[:MAXIMO_OFERTAS]
    fechas = sorted({o["fecha"] for o in lista if o["fecha"]})
    return lista, "Catálogo de ofertas de TRAZA" + (f", consultado el {fechas[-1]}" if fechas else "")


def _ofertas_posibles(sesion: Sesion) -> tuple[list[dict[str, Any]], list[str], str]:
    """(ofertas posibles con motivos, párrafos extra, fuente). Sin negocio: catálogo general (CL-5)."""
    negocios = _negocios_propios(sesion)
    if not negocios:
        lista, fuente = _ofertas_catalogo(sesion)
        return lista, ["Todavía no encuentro un negocio registrado a su nombre, así que no puedo cruzar las ofertas con su caso. Estas son las vigentes para todos."], fuente
    catalogo = _catalogo(sesion)
    vistas: dict[str, dict[str, Any]] = {}
    for negocio in negocios:
        try:
            cruces = ofertas.activa().ofertas_posibles_para(sesion, negocio)
        except NoEncontrado:
            continue  # un negocio que la fuente de ofertas no ve no detiene el cruce de los demás
        for cruce in cruces:
            codigo = str(cruce.get("oferta_codigo") or "")
            base = catalogo.get(codigo)
            if base is None or codigo in vistas:
                continue
            vistas[codigo] = {
                **base, "posible": True, "motivos": [str(m) for m in cruce.get("motivos") or []],
                "por_confirmar": [str(m) for m in cruce.get("por_confirmar") or []],
            }
    lista = list(vistas.values())[:MAXIMO_OFERTAS]
    if not lista:
        cat, fuente = _ofertas_catalogo(sesion)
        return cat, ["Ninguna oferta vigente cruza hoy con los datos de su negocio. Estas son las vigentes para todos."], fuente
    return lista, [], "Cruce por reglas del catálogo de ofertas con su negocio"


def _mi_entrega(sesion: Sesion) -> tuple[list[str], list[dict[str, Any]]]:
    """Las entregas del comerciante, tal como ya las ve en Mis apoyos (solo las suyas, sin puntajes)."""
    apoyos = entregas.mis_apoyos(sesion)
    if not apoyos:
        return ["Todavía no tiene entregas registradas en Mis apoyos. Cuando reciba un apoyo, aparecerá allí con su estado."], []
    filas = [
        {
            "apoyo": str(a.get("apoyo") or "Sin dato"), "entidad": str(a.get("entidad") or "Sin dato"),
            "fecha": str(a.get("fecha") or "Sin dato"), "estado": ESTADOS_LEGIBLES.get(str(a.get("estado")), str(a.get("estado"))),
            "puede_reportar": bool(a.get("puede_reportar")),
        }
        for a in apoyos[:MAXIMO_OFERTAS]
    ]
    ultima = filas[0]
    return [f"Su entrega más reciente es {ultima['apoyo']}, de {ultima['entidad']}. Estado: {ultima['estado']}."], filas


def responder(sesion: Sesion, *, pantalla: str | None, texto: str, publico: bool = False) -> Fila:
    """Responde una pregunta de texto según la pantalla y el rol (CA-2 a CA-7, CA-10, CA-11)."""
    crudo = (texto or "").strip()
    if not crudo:
        raise ValorInvalido("Escriba su pregunta, por favor.")
    if len(crudo) > MAXIMO_CARACTERES:
        raise ValorInvalido(f"La pregunta es muy larga. Escríbala en menos de {MAXIMO_CARACTERES} caracteres.")
    limpio = conversacion.retirar_sensibles(crudo)
    rol = _rol(sesion, publico)
    p = ayudas.pantalla_para(pantalla, rol)
    tema = ayudas.elegir(p, rol, limpio)
    avisos = [AVISO_RETIRADO] if limpio != crudo else []
    respuesta: dict[str, Any] = {
        "pantalla": p.ruta, "nombre_pantalla": p.nombre, "tema": None, "entendida": False,
        "titulo": "No encontré esa respuesta", "parrafos": [*avisos, NO_ENTENDI],
        "fuente": f"Ayuda de la pantalla {p.nombre}", "ofertas": [], "entregas": [], "ir_a": None,
        "sugerencias": ayudas.sugeridas(p, rol), "privada": False,
    }
    if tema is None:
        libre = conversacion.responder_don_dato(
            limpio, contexto=_conocimiento(rol, f"Pantalla: {p.nombre}. Rol: {rol}.")
        )
        if libre:
            respuesta.update(
                tema="libre", entendida=True, titulo="Le ayudo con eso",
                parrafos=[*avisos, libre], fuente="Don Dato",
            )
        return respuesta
    respuesta.update(tema=tema.id, entendida=True, titulo=tema.titulo, parrafos=[*avisos, *tema.parrafos])
    if tema.ir_a:
        respuesta["ir_a"] = {"etiqueta": tema.ir_a[0], "ruta": tema.ir_a[1]}
    if tema.id == ayudas.OFERTAS_CATALOGO:
        lista, fuente = _ofertas_catalogo(sesion)
        respuesta.update(ofertas=lista, fuente=fuente)
    elif tema.id == ayudas.ESTADO_ENTREGA and rol == ROL_COMERCIANTE:
        extra, filas = _mi_entrega(sesion)
        respuesta.update(entregas=filas, fuente="Sus entregas en TRAZA (Mis apoyos)", privada=True, parrafos=[*avisos, *extra])
    elif tema.id == ayudas.OFERTAS_POSIBLES and rol == ROL_COMERCIANTE:
        lista, extra, fuente = _ofertas_posibles(sesion)
        respuesta.update(ofertas=lista, fuente=fuente, privada=True, parrafos=[*avisos, *(extra or tema.parrafos)])
    return respuesta


def responder_en_canal(sesion: Sesion, *, texto: str) -> Fila:
    """Respuesta para un canal sin pantallas (WhatsApp): busca en las ayudas públicas de todas las pantallas.

    Primero la ayuda general; si no hay tema, la primera pantalla pública cuya ayuda curada lo
    tenga; si ninguna, el modelo de lenguaje (si hay llave) con todas las ayudas públicas como
    contexto, para que responda con la información de la página y no con suposiciones.
    """
    crudo = (texto or "").strip()
    limpio = conversacion.retirar_sensibles(crudo)
    if ayudas.elegir(ayudas.GENERAL, ayudas.PUBLICO, limpio) is not None:
        return responder(sesion, pantalla=None, texto=texto, publico=True)
    for p in ayudas.PANTALLAS:
        if ayudas.PUBLICO in p.roles and ayudas.elegir(p, ayudas.PUBLICO, limpio) is not None:
            return responder(sesion, pantalla=p.ruta, texto=texto, publico=True)
    libre = conversacion.responder_don_dato(limpio, contexto=_conocimiento_publico())
    base = {
        "pantalla": ayudas.GENERAL.ruta, "nombre_pantalla": ayudas.GENERAL.nombre, "ofertas": [], "entregas": [],
        "ir_a": None, "privada": False, "sugerencias": ayudas.sugeridas(ayudas.GENERAL, ayudas.PUBLICO),
    }
    avisos = [AVISO_RETIRADO] if limpio != crudo else []
    if libre:
        return {**base, "tema": "libre", "entendida": True, "titulo": "Le ayudo con eso",
                "parrafos": [*avisos, libre], "fuente": "Don Dato"}
    return {**base, "tema": None, "entendida": False, "titulo": "No encontré esa respuesta",
            "parrafos": [*avisos, NO_ENTENDI_CANAL], "fuente": "Ayuda de TRAZA"}


def _conocimiento(rol: str, encabezado: str) -> str:
    """Las ayudas curadas del rol en todas las pantallas, como contexto del modelo de lenguaje.

    El modelo responde solo con esto: así dice lo que la página dice y no lo que supone.
    """
    vistos: set[str] = set()
    lineas = [encabezado, "Información de TRAZA (ayudas de la página):"]
    for p in (ayudas.GENERAL, *ayudas.PANTALLAS):
        if rol not in p.roles:
            continue
        for t in ayudas.temas_de(p, rol):
            if t.id in vistos:
                continue
            vistos.add(t.id)
            lineas.append(f"- {t.titulo}: {' '.join(t.parrafos)}")
    return "\n".join(lineas)


def _conocimiento_publico() -> str:
    return _conocimiento(
        ayudas.PUBLICO,
        "Canal: WhatsApp, sin pantallas; no menciones botones, mapas ni el cursor. Rol: público. "
        "Para inscribirse por WhatsApp la persona escribe REGISTRARME.",
    )


def transcribir_pregunta(sesion: Sesion, *, audio: bytes, tipo_mime: str | None, publico: bool = False) -> Fila:
    """Nota de voz a texto con el proveedor del stack (ADR 0005), en memoria. Devuelve el texto ya filtrado (CA-8).

    Atiende a los mismos que `responder`: el entregador y la entidad reciben Prohibido antes de
    que el audio salga hacia el proveedor.
    """
    _rol(sesion, publico)
    texto = conversacion.transcribir_nota(sesion, audio, tipo_mime, origen=str(uuid.uuid4()))
    return {"texto": conversacion.retirar_sensibles(texto)[:MAXIMO_CARACTERES]}


# ------------------------------------------------------------------ voz de salida (ADR 0015)

_AUDIOS: dict[str, bytes] = {}  # el texto curado no cambia: su audio se genera una vez por proceso
_MAXIMO_AUDIOS = 200


def texto_para_hablar(sesion: Sesion, *, pantalla: str | None, tema: str | None, publico: bool = False) -> str:
    """El texto curado que Don Dato dice en voz alta: el saludo de la pantalla o un tema suyo.

    Nunca incluye lo que viene de la persona (sus entregas, sus ofertas posibles): eso queda escrito.
    """
    rol = _rol(sesion, publico)
    p = ayudas.pantalla_para(pantalla, rol)
    if not tema:
        return p.saludo
    elegido = next((t for t in ayudas.temas_de(p, rol) if t.id == tema), None)
    if elegido is None:
        raise ValorInvalido("Ese tema no existe en esta pantalla.")
    return " ".join([elegido.titulo.rstrip(".") + ".", *elegido.parrafos])


def hablar(sesion: Sesion, *, pantalla: str | None, tema: str | None, publico: bool = False) -> bytes:
    """Audio MP3 del texto curado con la voz de Don Dato (hombre, español de Colombia)."""
    texto = texto_para_hablar(sesion, pantalla=pantalla, tema=tema, publico=publico)
    if not conversacion.voz_de_salida_disponible():
        raise ValorInvalido("La voz de Don Dato no está disponible. La respuesta sigue escrita.")
    audio = _AUDIOS.get(texto)
    if audio is None:
        audio = conversacion.sintetizar_voz(texto)
        if len(_AUDIOS) >= _MAXIMO_AUDIOS:
            _AUDIOS.clear()
        _AUDIOS[texto] = audio
    return audio
