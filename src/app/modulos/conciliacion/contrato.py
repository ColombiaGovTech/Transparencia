"""Contrato público del módulo conciliación (issue 16).

La simulación compara solo por igualdad exacta del seudónimo del documento: toda
coincidencia es de banda muy alta con puntaje 1. La comparación difusa del ADR 0006
(nombre del negocio, dirección, distancia) la trae el issue 16. Las funciones marcadas
`# SIMULADO` se reemplazan sin cambiar la firma (ver docs/desarrollo/contratos.md).

Las coincidencias no tienen tabla todavía: se deducen de los registros de ayuda y del
padrón (una coincidencia confirmada es un registro ya vinculado) y solo las rechazadas
se recuerdan en memoria (`nucleo.simulacion`).
"""

from __future__ import annotations

import unicodedata
from typing import Literal
from uuid import UUID, uuid5

from ...nucleo import cruce, eventos, seudonimo, simulacion
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Prohibido, Sesion, ValorInvalido
from ..identidad import contrato as identidad
from ..ingesta import contrato as ingesta

ISSUE = 16

# Umbrales de banda del ADR 0006, configurables en el real.
UMBRAL_MUY_ALTA = 0.90
UMBRAL_MEDIA = 0.70
_ESPACIO = UUID("6c2a7d54-1b80-4d0c-8a5e-3f9d0b7a4c21")
PESOS_DE_ENTREGA = {"confirmada": 1.0, "reportada": 1.0}  # el cruce solo pregunta si hay, no cuánto pesa


def _banda_de(puntaje: float) -> Literal["muy alta", "media", "baja"]:
    """Banda de una coincidencia según su puntaje de 0 a 1."""
    return "muy alta" if puntaje >= UMBRAL_MUY_ALTA else "media" if puntaje >= UMBRAL_MEDIA else "baja"


def _coincidencias(sesion: Sesion, registros: list[Fila]) -> list[Fila]:
    padron = {(b["seudonimo_documento"], b["version_llave"]): b for b in identidad.listar_beneficiarios(sesion)}
    resultado: list[Fila] = []
    for r in sorted(registros, key=lambda f: f["id"]):
        if r["seudonimo_documento"] is None:
            continue
        b = padron.get((r["seudonimo_documento"], r["version_llave"]))
        if b is None or r["beneficiario_id"] not in (None, b["id"]):
            continue  # sin coincidencia, o ya vinculado a otra persona
        ident = str(uuid5(_ESPACIO, f"{r['id']}|{b['id']}"))
        with simulacion.lock:
            rechazada = ident in simulacion.coincidencias_rechazadas
        estado = "confirmada" if r["beneficiario_id"] == b["id"] else "rechazada" if rechazada else "pendiente"
        puntaje = 1.0
        resultado.append({
            "id": ident,
            "registro_ayuda_id": r["id"],
            "beneficiario_id": b["id"],
            "organizacion_id": r["organizacion_id"],
            "puntaje": puntaje,
            "banda": _banda_de(puntaje),
            "motivos": [{"campo": "documento", "tipo": "exacta", "peso": 1.0}],
            "estado": estado,
            "tipo_apoyo": r["tipo_apoyo"],
            "fecha": r["fecha"],
            "archivo_origen": r["archivo_origen"],
            "certeza_fuente": r["certeza"],
        })
    return resultado


# SIMULADO: lo reemplaza el issue #16
def buscar_coincidencias(sesion: Sesion, importacion_id: UUID) -> list[Fila]:
    """Compara una importación con el padrón de la entidad y devuelve coincidencias con su banda.

    Trae las de cualquier estado (pendiente, confirmada o rechazada). Ninguna vincula por
    sí sola: la vinculación la confirma una persona con `resolver_coincidencia`.
    """
    registros = ingesta.registros_de_importacion(sesion, importacion_id)
    if not registros and ingesta.resumen_importacion(sesion, importacion_id) is None:
        raise NoEncontrado("La importación no existe o la sesión no puede verla.")
    return _coincidencias(sesion, registros)


# SIMULADO: lo reemplaza el issue #16
def coincidencias_de(sesion: Sesion, beneficiario_id: UUID) -> list[Fila]:
    """Coincidencias de un beneficiario del padrón con los registros de ayuda de la organización.

    Lo usa puntaje: una pendiente de banda muy alta o media cuenta en parte, una confirmada
    cuenta completa y una rechazada deja de contar.
    """
    return [
        c for c in _coincidencias(sesion, ingesta.listar_registros_de_ayuda(sesion))
        if c["beneficiario_id"] == str(beneficiario_id)
    ]


# SIMULADO: lo reemplaza el issue #16
def resolver_coincidencia(
    sesion: Sesion, coincidencia_id: UUID, resolucion: Literal["confirmada", "rechazada"]
) -> Fila:
    """Una persona confirma o rechaza. Publica `CoincidenciaResuelta`. Regla 1.

    Confirmar vincula el registro de ayuda con el beneficiario; rechazar hace que deje de
    contar. Repetir la misma resolución no cambia nada; resolver al revés es un conflicto.
    """
    c = sesion.claims
    if not c.opera_su_organizacion or c.usuario_id is None:
        raise Prohibido("Una persona de la entidad, identificada, es quien confirma o rechaza (regla 1).")
    if resolucion not in ("confirmada", "rechazada"):
        raise ValorInvalido("La resolución es 'confirmada' o 'rechazada'.")
    actual = next(
        (x for x in _coincidencias(sesion, ingesta.listar_registros_de_ayuda(sesion)) if x["id"] == str(coincidencia_id)),
        None,
    )
    if actual is None:
        raise NoEncontrado("La coincidencia no existe o la sesión no puede verla.")
    if actual["estado"] == resolucion:
        return actual
    if actual["estado"] != "pendiente":
        raise Conflicto(f"La coincidencia ya fue {actual['estado']}.")
    if resolucion == "confirmada":
        ingesta.vincular_registro(sesion, actual["registro_ayuda_id"], actual["beneficiario_id"])
    else:
        with simulacion.lock:
            simulacion.coincidencias_rechazadas[actual["id"]] = {"por": str(c.usuario_id)}
    sesion.repo("conciliacion").auditar(
        "coincidencia.resolver", "coincidencia", actual["id"], {"resolucion": resolucion}
    )
    eventos.publicar(
        eventos.CoincidenciaResuelta(
            coincidencia_id=UUID(actual["id"]), organizacion_id=UUID(actual["organizacion_id"]), resolucion=resolucion
        ),
        sesion,
    )
    return {**actual, "estado": resolucion}


def _tipo(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return sin_tildes.lower().strip()


# SIMULADO: lo reemplaza el issue #16
def clasificar_cruce(
    sesion: Sesion, tipo_documento: str, numero_documento: str, tipo_apoyo: str
) -> Literal["posible duplicado", "posible complemento"] | None:
    """Devuelve solo la clase del cruce con otras entidades, nunca quién ni qué recibió.

    Parte siempre del padrón de la propia entidad: si la persona no está en él, devuelve
    None sin mirar nada más. Con el mismo tipo de apoyo en otra entidad es "posible
    duplicado"; con otro tipo, "posible complemento"; sin nada, None. Los tipos de apoyo
    de las otras entidades llegan del núcleo (`nucleo.cruce`), que no entrega filas: aquí
    solo se decide la clase.
    """
    if not sesion.claims.es_de_entidad:
        raise Prohibido("El cruce entre entidades lo consultan las entidades autorizadas.")
    propia = identidad.buscar_beneficiario_por_documento(sesion, tipo_documento, numero_documento)
    if propia is None:
        return None
    personas = seudonimo.seudonimos_candidatos(tipo_documento, numero_documento)
    deseado = _tipo(tipo_apoyo)
    tipos_ajenos = cruce.tipos_de_apoyo_en_otras_entidades(sesion, personas, PESOS_DE_ENTREGA)
    if not tipos_ajenos:
        return None
    return "posible duplicado" if deseado in tipos_ajenos else "posible complemento"


# SIMULADO: lo reemplaza el issue #16
def senales_de_registro_ciudadano(sesion: Sesion) -> list[Fila]:
    """Registros ciudadanos que podrían ser los de personas que la entidad ya conoce.

    Lo que un comerciante registra por su cuenta no lo ve ninguna entidad. Aquí aparece solo como
    señal: `{"registro_ciudadano_id", "clase", "senal"}`, sin nombre, teléfono, documento ni
    negocio. La clase es "posible duplicado" si la persona ya está en el padrón de la entidad y
    "posible complemento" si la entidad solo la conoce por un registro de ayuda de sus archivos.
    La señal es siempre el documento exacto (ADR 0006); la comparación difusa la trae el issue 16.

    Parte siempre de lo que la entidad ya tiene: si no conoce a la persona, no hay señal, así que
    nadie recorre el registro ciudadano adivinando documentos. Con el identificador la entidad
    puede tomar el registro (`identidad.tomar_registro`) y verlo completo; los que ya tomó no
    aparecen. Solo las entidades autorizadas.
    """
    simulacion.exigir_entidad(sesion, "La señal de registros ciudadanos")
    propia = None if sesion.claims.organizacion_id is None else str(sesion.claims.organizacion_id)
    padron = {
        (b["seudonimo_documento"], b["version_llave"])
        for b in identidad.listar_beneficiarios(sesion) if b["organizacion_id"] == propia
    }
    en_archivos = {
        (r["seudonimo_documento"], r["version_llave"])
        for r in ingesta.listar_registros_de_ayuda(sesion) if r["seudonimo_documento"] is not None
    }
    tomados = {t["beneficiario_id"] for t in identidad.listar_tomas(sesion)}
    coincidentes = cruce.registros_ciudadanos_que_coinciden(sesion, padron | en_archivos)
    senales = [
        {
            "registro_ciudadano_id": registro_id,
            "clase": "posible duplicado" if persona in padron else "posible complemento",
            "senal": "documento",
        }
        for persona, registro_id in coincidentes.items()
        if registro_id not in tomados
    ]
    return sorted(senales, key=lambda f: f["registro_ciudadano_id"])
