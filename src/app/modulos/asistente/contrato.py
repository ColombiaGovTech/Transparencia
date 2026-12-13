"""Contrato público del módulo asistente: Don Dato (ADR 0015).

Don Dato responde una pregunta de texto según la pantalla y el rol de la sesión, con las ayudas
curadas de `ayudas.py` y las ofertas del puerto de `ofertas.py`. Reglas del diseño:

- El texto pasa primero por el filtro del registro: documento, celular y clave se retiran
  (regla 5). No se guarda la pregunta ni la respuesta.
- No hay modelo de lenguaje: si ninguna ayuda coincide, se dice y se sugieren preguntas.
- Don Dato no crea, cambia ni anula datos. Puede proponer ir a otra pantalla (`ir_a`).
- La respuesta es canal-neutra: un adaptador (Telegram, WhatsApp) puede usar `responder`.
"""

from __future__ import annotations

import uuid
from typing import Any
from uuid import UUID

from ...nucleo.claims import ROL_COMERCIANTE
from ...nucleo.datos.protocolo import Fila, Prohibido, Sesion, ValorInvalido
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
    """Qué puede hacer Don Dato en esta instalación: voz de entrada y su aviso previo."""
    voz = conversacion.voz_disponible()
    return {"voz_entrada": voz, "aviso_voz": conversacion.aviso_de_voz() if voz else None}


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
        for cruce in ofertas.activa().ofertas_posibles_para(sesion, negocio):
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


def transcribir_pregunta(sesion: Sesion, *, audio: bytes, tipo_mime: str | None) -> Fila:
    """Nota de voz a texto con el proveedor del stack (ADR 0005), en memoria. Devuelve el texto ya filtrado (CA-8)."""
    texto = conversacion.transcribir_nota(sesion, audio, tipo_mime, origen=str(uuid.uuid4()))
    return {"texto": conversacion.retirar_sensibles(texto)[:MAXIMO_CARACTERES]}
