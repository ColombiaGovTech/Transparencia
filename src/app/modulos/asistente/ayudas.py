"""Ayudas curadas de Don Dato, por pantalla y rol (issue Don Dato, ADR 0015).

Cada pantalla de la interfaz (`area/pagina`, la misma dirección del hash) tiene un saludo,
preguntas sugeridas y temas. Un tema lleva las palabras que lo activan, su respuesta y, si
conviene, una pantalla a la que se propone ir con un botón que la persona toca. Los textos
describen lo que la pantalla muestra hoy; si una pantalla cambia, se actualiza aquí.

Nada de este archivo depende de un modelo de lenguaje: la respuesta es siempre uno de estos
textos, y su fuente es la pantalla de donde sale.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from ...nucleo.claims import ROL_COMERCIANTE
PUBLICO = "publico"  # visitante sin sesión


@dataclass(frozen=True)
class Tema:
    id: str
    pregunta: str  # la pregunta sugerida que activa este tema tal cual
    claves: tuple[str, ...]  # palabras o frases normalizadas (sin tildes, en minúscula)
    titulo: str
    parrafos: tuple[str, ...]
    ir_a: tuple[str, str] | None = None  # (etiqueta del botón, ruta del hash)


@dataclass(frozen=True)
class Pantalla:
    ruta: str
    nombre: str
    roles: tuple[str, ...]
    saludo: str
    temas: tuple[Tema, ...]
    sugeridas: tuple[str, ...] = field(default=())  # ids de temas, en orden


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes ni signos, con espacios simples y un espacio al inicio."""
    base = unicodedata.normalize("NFD", (texto or "").lower())
    sin_tildes = "".join(c for c in base if unicodedata.category(c) != "Mn")
    limpio = "".join(c if c.isalnum() else " " for c in sin_tildes)
    return " " + " ".join(limpio.split()) + " "


# ------------------------------------------------------------------ temas comunes

OFERTAS_CATALOGO = "ofertas_catalogo"
OFERTAS_POSIBLES = "ofertas_posibles"
ESTADO_ENTREGA = "estado_entrega"

T_OFERTAS = Tema(
    OFERTAS_CATALOGO, "¿Qué ofertas de apoyo hay?",
    ("oferta", "ofertas", "apoyos", "ayudas hay", "programas", "convocatoria", "credito", "subsidio", "beneficios"),
    "Ofertas de apoyo vigentes",
    ("Estas son las ofertas vigentes del catálogo de TRAZA. Cada una dice quién la da y para quién es.",),
)
T_POSIBLES = Tema(
    OFERTAS_POSIBLES, "¿Qué oferta me puede servir?",
    ("me puede servir", "me sirve", "me sirven", "puedo aplicar", "soy elegible", "cumplo", "para mi negocio", "que apoyo me", "que ayuda me", "a cuales"),
    "Ofertas que podrían servirle",
    ("Crucé las ofertas vigentes con los datos de su negocio. Son posibles: la entidad revisa y confirma antes de avisarle.",),
)
T_DATOS = Tema(
    "mis_datos", "¿Qué hacen con mis datos?",
    ("mis datos", "privacidad", "habeas", "quien ve", "quien puede ver", "datos personales", "es seguro", "comparten"),
    "Sus datos en TRAZA",
    (
        "Su documento se guarda como seudónimo y nunca se muestra completo. Lo que se publica en el observatorio son cifras por zona con al menos cinco personas, nunca un nombre.",
        "Lo que usted le pregunta a Don Dato no se guarda. Si escribe un documento, un celular o una clave, se retira antes de responderle.",
    ),
)
T_DON_DATO = Tema(
    "don_dato", "¿Qué puede hacer Don Dato?",
    ("que puedes", "que puede hacer", "quien eres", "don dato", "como funciona esto", "ayuda", "como te uso"),
    "Lo que hace Don Dato",
    (
        "Le explico la pantalla en la que está, le digo cuál es el siguiente paso y le muestro las ofertas de apoyo vigentes.",
        "No hago trámites por usted: cuando algo se puede hacer en otra pantalla, le dejo un botón para ir y usted decide.",
        "Puede escribirme o, si su navegador lo permite, hablarme con el micrófono. Mis respuestas también se pueden escuchar.",
    ),
)
COMUNES = (T_OFERTAS, T_DATOS, T_DON_DATO)


# ------------------------------------------------------------------ pantallas

PANTALLAS: tuple[Pantalla, ...] = (
    Pantalla(
        "comerciante/mi-registro", "Mi registro", (ROL_COMERCIANTE,),
        "Hola, soy Don Dato. Aquí están su QR y sus apoyos. Le puedo contar cómo va su entrega o ayudarle a reportar un problema.",
        (
            Tema(
                ESTADO_ENTREGA, "¿Cómo va mi entrega?",
                ("como va", "mi entrega", "mis entregas", "estado", "en que va", "ya me llego", "mi apoyo", "mis apoyos", "cuando llega"),
                "Su entrega",
                ("Esto es lo que TRAZA tiene de sus entregas, con su estado, la entidad que entrega y la fecha de la jornada.",),
            ),
            Tema(
                "reportar", "¿Cómo reporto un problema con mi entrega?",
                ("reporto", "reportar", "problema", "no me llego", "me falto", "incompleta", "queja", "me cobraron", "me piden plata"),
                "Reportar un problema",
                (
                    "En esta misma pantalla, en Mis apoyos, las entregas que se pueden reportar tienen el botón Reportar un problema. Elija No recibí esta entrega u Otro problema con la entrega y cuéntelo brevemente: la entrega queda observada y una persona de la entidad la revisa.",
                    "Recibir un apoyo de TRAZA no cuesta nada. Si alguien le pide plata por una entrega, repórtelo así.",
                ),
            ),
            Tema(
                "qr", "¿Qué es mi QR y para qué sirve?",
                ("qr", "codigo", "mi codigo"),
                "Su QR",
                (
                    "Su QR identifica su registro sin mostrar su nombre ni su documento. El entregador lo escanea para saber que la entrega es para usted.",
                    "Muéstrelo solo en el momento de recibir. Si cree que alguien lo copió, toque Perdí mi celular o creo que copiaron mi QR: el actual deja de servir y recibe uno nuevo de inmediato.",
                ),
            ),
            Tema(
                "confirmar", "¿Cómo confirmo una entrega que recibí?",
                ("confirmo", "confirmar", "recibi", "me llego", "llego"),
                "Confirmar una entrega",
                (
                    "Cuando el entregador escanea su QR, la entrega aparece en Entregas por confirmar. Toque Sí, la recibí solo si de verdad recibió el apoyo.",
                    "Si no llegó o llegó con problemas, use Reportar un problema en Mis apoyos: lo revisa una persona de la entidad.",
                ),
            ),
            Tema(
                "revocar", "¿Cuándo debo revocar mi QR?",
                ("revocar", "revoco", "perdi", "robaron", "copiaron", "nuevo qr"),
                "Revocar su QR",
                ("Revóquelo si perdió el celular, si alguien le tomó foto al código o si duda de su uso. Toque Perdí mi celular o creo que copiaron mi QR, escriba el motivo y confirme: recibe uno nuevo de inmediato y el anterior queda anulado, con constancia.",),
            ),
            T_POSIBLES,
        ),
        (ESTADO_ENTREGA, "reportar", "qr", OFERTAS_POSIBLES),
    ),
    Pantalla(
        "observatorio/cifras", "Cifras por zona", (PUBLICO, ROL_COMERCIANTE),
        "Hola, soy Don Dato. Aquí están las cifras públicas de la atención por zona.",
        (
            Tema(
                "de_donde", "¿De dónde salen estas cifras?",
                ("de donde", "fuente", "salen", "datos", "corte"),
                "Origen de las cifras",
                ("Salen de los registros de TRAZA, agregados por zona en cortes con fecha. Cada cifra muestra su corte.",),
            ),
            Tema(
                "mapa", "¿Qué muestra el mapa?",
                ("mapa", "colores", "zona", "zonas", "hexagono", "hexagonos", "comuna", "capas"),
                "El mapa",
                (
                    "Cada zona del mapa muestra su cifra agregada, sin señalar a ninguna persona ni dirección. Pase el cursor o toque una zona para ver su cifra.",
                    "La misma cifra está en la tabla de abajo, por si el mapa no carga. El botón de capas, arriba a la derecha, cambia el fondo de calles.",
                ),
            ),
            Tema(
                "ocultas", "¿Por qué algunas zonas no aparecen?",
                ("no aparece", "no aparecen", "ocultas", "faltan", "privacidad", "por que no"),
                "Zonas sin cifra",
                ("Una zona con menos de cinco personas no muestra su número: sale como Menos de 5 o como Dato protegido. Así nadie se puede identificar por una cifra pequeña.",),
            ),
        ),
        ("mapa", "de_donde", "ocultas", OFERTAS_CATALOGO),
    ),
    Pantalla(
        "registro/chat", "Registrarse por chat", (PUBLICO, ROL_COMERCIANTE),
        "Hola, soy Don Dato. Este chat le ayuda a registrar su negocio afectado.",
        (
            Tema(
                "como_registro", "¿Cómo me registro?",
                ("registro", "registrar", "registrarme", "inscribir"),
                "Registrarse",
                (
                    "Cuéntele al chat de su negocio y de lo que perdió, por escrito o con una nota de voz. Le pregunta solo lo que falte y al final le muestra un resumen.",
                    "El registro se crea solo cuando usted confirma el resumen y acepta el aviso de tratamiento de datos. Si prefiere, use el formulario web.",
                ),
            ),
        ),
        ("como_registro", "mis_datos", OFERTAS_CATALOGO),
    ),
)

POR_RUTA = {p.ruta: p for p in PANTALLAS}

GENERAL = Pantalla(
    "general", "TRAZA", (PUBLICO, ROL_COMERCIANTE),
    "Hola, soy Don Dato. Le ayudo a usar TRAZA. ¿Qué necesita?",
    (),
    ("don_dato", OFERTAS_CATALOGO, "mis_datos"),
)


def pantalla_para(ruta: str | None, rol: str) -> Pantalla:
    """La pantalla pedida si existe y es del rol; si no, la ayuda general (CL-6)."""
    p = POR_RUTA.get((ruta or "").strip().strip("#/"))
    if p is not None and rol in p.roles:
        return p
    return GENERAL


def temas_de(p: Pantalla, rol: str) -> tuple[Tema, ...]:
    """Temas de la pantalla y los comunes; las ofertas posibles solo para el comerciante."""
    propios = tuple(t for t in p.temas if t.id != OFERTAS_POSIBLES or rol == ROL_COMERCIANTE)
    extra = (T_POSIBLES,) if rol == ROL_COMERCIANTE and all(t.id != OFERTAS_POSIBLES for t in propios) else ()
    return propios + extra + COMUNES


def sugeridas(p: Pantalla, rol: str) -> list[str]:
    """Hasta cuatro preguntas sugeridas, en el orden de la pantalla."""
    por_id = {t.id: t for t in temas_de(p, rol)}
    ids = list(p.sugeridas) + ["don_dato", OFERTAS_CATALOGO, "mis_datos"]
    vistas: list[str] = []
    for i in ids:
        t = por_id.get(i)
        if t is not None and t.pregunta not in vistas:
            vistas.append(t.pregunta)
    return vistas[:4]


def elegir(p: Pantalla, rol: str, texto: str) -> Tema | None:
    """El tema con más palabras presentes en el texto. Una pregunta sugerida gana siempre."""
    temas = temas_de(p, rol)
    q = normalizar(texto)
    for t in temas:
        if normalizar(t.pregunta) == q:
            return t
    mejor, puntaje = None, 0
    for t in temas:
        p_t = sum(len(c.split()) + 1 for c in t.claves if f" {c} " in q or (len(c) > 5 and f" {c}" in q))
        if p_t > puntaje:
            mejor, puntaje = t, p_t
    return mejor
