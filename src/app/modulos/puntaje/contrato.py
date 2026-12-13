"""Contrato público del módulo puntaje (issue 17).

La simulación aplica la fórmula del ADR 0007 sobre la evidencia que ya existe en los datos:

    f = peso x certeza        P = 1 - (1 - f1) x (1 - f2) x ... x (1 - fn)

Calcula sobre demanda en vez de guardar una fila por recálculo, así que repetir, reordenar
o anular un evento no cambia el resultado. Solo lo ven las entidades autorizadas (regla 5
y flujo del puntaje): cada función lanza `Prohibido` a un entregador o a un comerciante.
Las funciones marcadas `# SIMULADO` se reemplazan sin cambiar la firma (ver
docs/desarrollo/contratos.md).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from uuid import UUID

from ...nucleo import cruce, simulacion
from ...nucleo.datos.protocolo import Fila, NoEncontrado, Sesion
from ..conciliacion import contrato as conciliacion
from ..entregas import contrato as entregas
from ..identidad import contrato as identidad
from ..ingesta import contrato as ingesta

ISSUE = 17

# Columnas de la fila que devuelven `puntaje_de` y `recalcular` (el guion de demo las lee por nombre).
COLUMNAS = (
    "beneficiario_id", "programa_id", "tipo_apoyo", "periodo_inicio", "periodo_fin",
    "probabilidad", "porcentaje", "motivos", "aviso", "parametros",
)

# Pesos iniciales del ADR 0007: configurables y sin calibrar.
PESO_ENTREGA_CONFIRMADA = 0.95
PESO_ENTREGA_REPORTADA = 0.60
CERTEZA_MAXIMA_DE_FUENTE = ingesta.CERTEZA_MAXIMA_DE_FUENTE
VERSION_DE_PARAMETROS = "adr-0007/simulado-1"
AVISO = "Un puntaje bajo indica ausencia de evidencia en los datos disponibles, no prueba de que no haya recibido."

_RAZON_POR_ESTADO = {
    "programada": "programada", "asignada": "asignada", "en_camino": "en camino", "observada": "en revisión",
}


def _tipo(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return sin_tildes.lower().strip()


def _combinar(factores: list[float]) -> float:
    """Noisy-OR: 1 menos el producto de lo que cada evidencia deja sin explicar."""
    resto = 1.0
    for f in factores:
        resto *= 1.0 - f
    return round(1.0 - resto, 6)


@dataclass
class _Contexto:
    """Lo que se lee una vez por llamada para calcular el puntaje de varias personas."""

    sesion: Sesion
    jornadas: dict[str, Fila | None] = field(default_factory=dict)
    programas: dict[str, Fila | None] = field(default_factory=dict)
    entregas: dict[str, list[Fila]] = field(default_factory=dict)
    registros: dict[str, list[Fila]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for e in entregas.listar_entregas(self.sesion):
            self.entregas.setdefault(e["beneficiario_id"], []).append(e)
        for r in ingesta.listar_registros_de_ayuda(self.sesion):
            if r["beneficiario_id"] is not None:
                self.registros.setdefault(r["beneficiario_id"], []).append(r)

    def jornada(self, jornada_id: str) -> Fila | None:
        if jornada_id not in self.jornadas:
            self.jornadas[jornada_id] = entregas.obtener_jornada(self.sesion, jornada_id)
        return self.jornadas[jornada_id]

    def programa(self, programa_id: str) -> Fila | None:
        if programa_id not in self.programas:
            self.programas[programa_id] = entregas.obtener_programa(self.sesion, programa_id)
        return self.programas[programa_id]


def _en_periodo(fecha: str | None, programa: Fila) -> str | None:
    """None si cuenta; si no, la razón."""
    if fecha is None:
        return "sin fecha"
    if not date.fromisoformat(programa["periodo_inicio"]) <= date.fromisoformat(fecha) <= date.fromisoformat(programa["periodo_fin"]):
        return "fuera del periodo"
    return None


def _linea(tipo: str, *, peso: float, certeza: float, fecha: str | None, archivo: str | None,
           razon: str | None) -> dict[str, Any]:
    factor = 0.0 if razon else round(peso * certeza, 6)
    return {
        "origen": "propia", "tipo": tipo, "archivo_origen": archivo, "fecha": fecha,
        "peso": peso, "certeza": certeza, "factor": factor, "cuenta": razon is None and factor > 0, "razon": razon,
    }


def _calcular(ctx: _Contexto, beneficiario: Fila, programa: Fila, tipo_apoyo: str) -> Fila:
    deseado = _tipo(tipo_apoyo)
    b = beneficiario["id"]
    propias: list[dict[str, Any]] = []

    for e in ctx.entregas.get(b, []):
        jornada = ctx.jornada(e["jornada_id"])
        origen = ctx.programa(jornada["programa_id"]) if jornada else None
        if jornada is None or origen is None or _tipo(origen["tipo_apoyo"]) != deseado:
            continue
        peso = {"confirmada": PESO_ENTREGA_CONFIRMADA, "reportada": PESO_ENTREGA_REPORTADA}.get(e["estado"], 0.0)
        razon = _RAZON_POR_ESTADO.get(e["estado"]) or _en_periodo(jornada["fecha"], programa)
        propias.append(_linea(f"entrega {e['estado'].replace('_', ' ')}", peso=peso, certeza=1.0,
                              fecha=jornada["fecha"], archivo=None, razon=razon))

    for r in ctx.registros.get(b, []):
        if _tipo(r["tipo_apoyo"]) != deseado:
            continue
        razon = _en_periodo(r["fecha"], programa) or (None if r["estado_entrega"] in (None, "entregado") else "no entregada")
        propias.append(_linea("ayuda histórica", peso=min(r["certeza"] or 0.0, CERTEZA_MAXIMA_DE_FUENTE), certeza=1.0,
                              fecha=r["fecha"], archivo=r["archivo_origen"], razon=razon))

    for c in conciliacion.coincidencias_de(ctx.sesion, UUID(b)):
        if c["estado"] == "confirmada" or _tipo(c["tipo_apoyo"]) != deseado:
            continue  # la confirmada ya cuenta como ayuda vinculada
        if c["estado"] == "rechazada":
            razon = "vínculo rechazado"
        else:
            razon = _en_periodo(c["fecha"], programa) or (None if c["banda"] in ("muy alta", "media") else "banda baja")
        propias.append(_linea("coincidencia pendiente de revisión", peso=min(c["certeza_fuente"] or 0.0, CERTEZA_MAXIMA_DE_FUENTE),
                              certeza=c["puntaje"], fecha=c["fecha"], archivo=c["archivo_origen"], razon=razon))

    # Una misma ayuda (persona, tipo, entidad y fecha) cuenta una vez: la de mayor factor.
    vistas: dict[str | None, dict[str, Any]] = {}
    for linea in sorted((x for x in propias if x["cuenta"]), key=lambda x: -x["factor"]):
        if linea["fecha"] in vistas:
            linea.update(cuenta=False, razon="duplicada", factor=0.0)
        else:
            vistas[linea["fecha"]] = linea
    cuentan = sorted((x for x in propias if x["cuenta"]), key=lambda x: (-x["factor"], x["tipo"], x["fecha"] or ""))
    restantes = [x for x in propias if not x["cuenta"]]
    acumulado: list[float] = []
    for linea in cuentan:
        acumulado.append(linea["factor"])
        linea["acumulado"] = _combinar(acumulado)

    # Evidencia de otras entidades: suma al total, pero llega ya agregada del núcleo y se muestra
    # como una sola línea sin detalle (regla 5). Esta entidad nunca lee la fila ajena.
    ajena = cruce.factor_de_otras_entidades(
        ctx.sesion,
        persona=(beneficiario["seudonimo_documento"], beneficiario["version_llave"]),
        tipo_apoyo=tipo_apoyo,
        periodo=(date.fromisoformat(programa["periodo_inicio"]), date.fromisoformat(programa["periodo_fin"])),
        pesos={"confirmada": PESO_ENTREGA_CONFIRMADA, "reportada": PESO_ENTREGA_REPORTADA},
        certeza_maxima=CERTEZA_MAXIMA_DE_FUENTE,
    )

    factores = [x["factor"] for x in cuentan] + ([ajena] if ajena > 0 else [])
    motivos = [*cuentan]
    if ajena > 0:
        motivos.append({"origen": "otra entidad", "tipo": "evidencia de otra entidad", "cuenta": True})
    motivos += sorted(restantes, key=lambda x: (x["tipo"], x["fecha"] or ""))
    p = _combinar(factores)
    return {
        "beneficiario_id": b,
        "programa_id": programa["id"],
        "tipo_apoyo": tipo_apoyo,
        "periodo_inicio": programa["periodo_inicio"],
        "periodo_fin": programa["periodo_fin"],
        "probabilidad": p,
        "porcentaje": round(p * 100, 1),
        "motivos": motivos,
        "aviso": AVISO,
        "parametros": {
            "version": VERSION_DE_PARAMETROS, "peso_entrega_confirmada": PESO_ENTREGA_CONFIRMADA,
            "peso_entrega_reportada": PESO_ENTREGA_REPORTADA, "certeza_maxima_de_fuente": CERTEZA_MAXIMA_DE_FUENTE,
        },
    }


# SIMULADO: lo reemplaza el issue #17
def recalcular(sesion: Sesion, beneficiario_id: UUID) -> list[Fila]:
    """Recalcula desde todas las evidencias vigentes; repetir un evento no cambia el resultado.

    Devuelve un puntaje por cada programa de la organización, con el tipo de apoyo y el
    periodo de ese programa.
    """
    simulacion.exigir_entidad(sesion, "El puntaje")
    beneficiario = identidad.obtener_beneficiario(sesion, beneficiario_id)
    if beneficiario is None:
        raise NoEncontrado("El beneficiario no existe o la sesión no puede verlo.")
    ctx = _Contexto(sesion)
    programas = sorted(entregas.listar_programas(sesion), key=lambda p: (p["periodo_inicio"], p["id"]))
    return [_calcular(ctx, beneficiario, p, p["tipo_apoyo"]) for p in programas]


# SIMULADO: lo reemplaza el issue #17
def puntaje_de(sesion: Sesion, beneficiario_id: UUID, tipo_apoyo: str, programa_id: UUID) -> Fila | None:
    """Último puntaje con sus motivos. Solo lo ven las entidades autorizadas.

    El periodo es el del programa; el tipo de apoyo, el pedido. None si el beneficiario o
    el programa no existen para esta sesión.
    """
    simulacion.exigir_entidad(sesion, "El puntaje")
    beneficiario = identidad.obtener_beneficiario(sesion, beneficiario_id)
    programa = entregas.obtener_programa(sesion, programa_id)
    if beneficiario is None or programa is None:
        return None
    return _calcular(_Contexto(sesion), beneficiario, programa, tipo_apoyo)


# SIMULADO: lo reemplaza el issue #17
def puntajes_ordenados(sesion: Sesion, programa_id: UUID, beneficiario_ids: list[UUID]) -> list[Fila]:
    """Un puntaje por cada identificador recibido, de menor a mayor probabilidad.

    Cada fila trae las columnas de `COLUMNAS`. Quien no se ve desde esta sesión vale 0 y lleva
    `motivos` vacíos: ordena, nunca excluye. Empata por identificador. Lo usa entregas para
    la lista de candidatos con su probabilidad al lado.
    """
    simulacion.exigir_entidad(sesion, "El puntaje")
    programa = entregas.obtener_programa(sesion, programa_id)
    if programa is None:
        raise NoEncontrado("El programa no existe o la sesión no puede verlo.")
    ctx = _Contexto(sesion)
    filas: dict[UUID, Fila] = {}
    for b in dict.fromkeys(beneficiario_ids):
        beneficiario = identidad.obtener_beneficiario(sesion, b)
        filas[b] = (
            _calcular(ctx, beneficiario, programa, programa["tipo_apoyo"])
            if beneficiario is not None
            else {
                "beneficiario_id": str(b), "programa_id": programa["id"], "tipo_apoyo": programa["tipo_apoyo"],
                "periodo_inicio": programa["periodo_inicio"], "periodo_fin": programa["periodo_fin"],
                "probabilidad": 0.0, "porcentaje": 0.0, "motivos": [], "aviso": AVISO,
                "parametros": {"version": VERSION_DE_PARAMETROS},
            }
        )
    return [filas[b] for b in sorted(beneficiario_ids, key=lambda b: (filas[b]["probabilidad"], str(b)))]


# SIMULADO: lo reemplaza el issue #17
def ordenar_por_puntaje(sesion: Sesion, programa_id: UUID, beneficiario_ids: list[UUID]) -> list[UUID]:
    """Ordena de menor a mayor probabilidad de recepción previa. Ordena, nunca excluye.

    Devuelve todos los identificadores recibidos. Quien no tiene evidencia, o no se ve
    desde esta sesión, vale 0 y va primero. Empata por identificador.
    """
    return [UUID(f["beneficiario_id"]) for f in puntajes_ordenados(sesion, programa_id, beneficiario_ids)]
