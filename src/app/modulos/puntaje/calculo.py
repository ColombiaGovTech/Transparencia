"""Del dato al puntaje: reúne las evidencias por los contratos de los demás módulos, calcula con el motor y guarda.

Este módulo no abre archivos ni conexiones y no lee las tablas de otro módulo: pide cada cosa a su contrato
(entregas, ingesta, conciliación, identidad) y la evidencia de otras entidades al cruce del núcleo, que solo
devuelve un número. Lo que calcula el motor se guarda en el historial; leer un puntaje no escribe nada.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from ...nucleo import cruce
from ...nucleo.datos.protocolo import Fila, NoEncontrado, Prohibido, Sesion, ValorInvalido
from ..conciliacion import contrato as conciliacion
from ..entregas import contrato as entregas
from ..identidad import contrato as identidad
from ..ingesta import contrato as ingesta
from . import historial, motor
from .parametros import vigentes as parametros_vigentes

# --- CONSTANTS ------------------------------------------------------------

AVISO = "Estimación. Un puntaje bajo indica ausencia de evidencia en los datos disponibles, no prueba de que no haya recibido."
ESTADO_ENTREGADO = "entregado"
MENSAJE_SIN_BENEFICIARIO = "El beneficiario no existe o la sesión no puede verlo."
MENSAJE_SIN_ORGANIZACION = "El puntaje se guarda en la organización de la sesión."
MENSAJE_TIPO_NO_OFRECIDO = "El tipo de apoyo no es de ningún programa de la entidad."


# --- MODELS ---------------------------------------------------------------

# What is read once per call so the score of several people shares it: parameters, programs, deliveries and aid.
@dataclass
class Contexto:
    sesion: Sesion
    parametros: motor.Parametros = field(default_factory=parametros_vigentes)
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

    # A jornada by id, read once.
    def jornada(self, jornada_id: str) -> Fila | None:
        if jornada_id not in self.jornadas:
            self.jornadas[jornada_id] = entregas.obtener_jornada(self.sesion, jornada_id)
        return self.jornadas[jornada_id]

    # A program by id, read once.
    def programa(self, programa_id: str) -> Fila | None:
        if programa_id not in self.programas:
            self.programas[programa_id] = entregas.obtener_programa(self.sesion, programa_id)
        return self.programas[programa_id]


# --- HELPERS --------------------------------------------------------------

# An ISO date as stored in a row, or None when the row has none.
def _fecha(texto: str | None) -> date | None:
    return None if texto is None else date.fromisoformat(texto)


# Rejects a type of aid that no program of the entity offers: a free type would let an entity probe, through the
# "evidence from another entity" line, what a person received elsewhere (CA-18).
def exigir_tipo_ofrecido(sesion: Sesion, tipo_apoyo: str) -> None:
    ofrecidos = {motor.normalizar_tipo(p["tipo_apoyo"]) for p in entregas.listar_programas(sesion)}
    if motor.normalizar_tipo(tipo_apoyo) not in ofrecidos:
        raise ValorInvalido(MENSAJE_TIPO_NO_OFRECIDO)


# Own evidence of a beneficiary for one type of aid: deliveries, linked aid records and pending matches.
def evidencias_de(ctx: Contexto, beneficiario: Fila, tipo_apoyo: str) -> list[motor.Evidencia]:
    deseado = motor.normalizar_tipo(tipo_apoyo)
    b = beneficiario["id"]
    evidencias: list[motor.Evidencia] = []
    # 1. A delivery takes its type of aid from the program of its jornada and its date from the jornada.
    for e in ctx.entregas.get(b, []):
        jornada = ctx.jornada(e["jornada_id"])
        origen = ctx.programa(jornada["programa_id"]) if jornada else None
        if jornada is None or origen is None or motor.normalizar_tipo(origen["tipo_apoyo"]) != deseado:
            continue
        evidencias.append(motor.Evidencia(
            f"entrega:{e['id']}", motor.CLASE_ENTREGA, _fecha(jornada["fecha"]), estado=e["estado"],
        ))
    # 2. An aid record already linked to the person; a record the source says was not delivered does not count.
    for r in ctx.registros.get(b, []):
        if motor.normalizar_tipo(r["tipo_apoyo"]) != deseado:
            continue
        evidencias.append(motor.Evidencia(
            f"registro:{r['id']}", motor.CLASE_AYUDA, _fecha(r["fecha"]), certeza_fuente=r["certeza"],
            entregada=r["estado_entrega"] in (None, ESTADO_ENTREGADO), archivo_origen=r["archivo_origen"],
        ))
    # 3. A match not yet resolved; a confirmed one is already the linked record above and counts there.
    for c in conciliacion.coincidencias_de(ctx.sesion, UUID(b)):
        if c["estado"] == motor.ESTADO_CONFIRMADA or motor.normalizar_tipo(c["tipo_apoyo"]) != deseado:
            continue
        evidencias.append(motor.Evidencia(
            f"registro:{c['registro_ayuda_id']}", motor.CLASE_COINCIDENCIA, _fecha(c["fecha"]), estado=c["estado"],
            certeza_fuente=c["certeza_fuente"], puntaje_coincidencia=c["puntaje"], banda=c["banda"],
            archivo_origen=c["archivo_origen"],
        ))
    return evidencias


# --- MAIN -----------------------------------------------------------------

# The score of one beneficiary for a type of aid, in the period of one program, as the contract returns it.
def calcular(ctx: Contexto, beneficiario: Fila, programa: Fila, tipo_apoyo: str) -> Fila:
    p = ctx.parametros
    periodo = motor.Periodo(date.fromisoformat(programa["periodo_inicio"]), date.fromisoformat(programa["periodo_fin"]))
    # 1. Other entities add to the total, but only as one number: this entity never reads their rows (rule 5).
    ajeno = cruce.factor_de_otras_entidades(
        ctx.sesion,
        persona=(beneficiario["seudonimo_documento"], beneficiario["version_llave"]),
        tipo_apoyo=tipo_apoyo,
        periodo=(periodo.inicio, periodo.fin),
        pesos={motor.ESTADO_CONFIRMADA: p.peso_entrega_confirmada, motor.ESTADO_REPORTADA: p.peso_entrega_reportada},
        certeza_maxima=p.certeza_maxima_de_fuente,
    )
    # 2. The engine weighs, deduplicates and combines; this function only adds what identifies the row.
    resultado = motor.calcular_puntaje(
        evidencias_de(ctx, beneficiario, tipo_apoyo), periodo=periodo, parametros=p, factor_ajeno=ajeno,
    )
    return {
        "beneficiario_id": beneficiario["id"],
        "programa_id": programa["id"],
        "tipo_apoyo": tipo_apoyo,
        "periodo_inicio": programa["periodo_inicio"],
        "periodo_fin": programa["periodo_fin"],
        "probabilidad": resultado.probabilidad,
        "porcentaje": resultado.porcentaje,
        "motivos": resultado.motivos,
        "aviso": AVISO,
        "parametros": resultado.parametros,
    }


# Recalculates from all current evidence and adds one new row per score; nothing saved before changes.
def recalcular_y_guardar(sesion: Sesion, beneficiario_id: UUID, causa: str) -> list[Fila]:
    # 1. The score is saved under the organization of the session, so it needs one and a beneficiary it can see.
    if sesion.claims.organizacion_id is None:
        raise Prohibido(MENSAJE_SIN_ORGANIZACION)
    beneficiario = identidad.obtener_beneficiario(sesion, beneficiario_id)
    if beneficiario is None:
        raise NoEncontrado(MENSAJE_SIN_BENEFICIARIO)
    # 2. One score per program of the organization, each with its own type of aid and period.
    ctx = Contexto(sesion)
    programas = sorted(entregas.listar_programas(sesion), key=lambda p: (p["periodo_inicio"], p["id"]))
    filas = [calcular(ctx, beneficiario, p, p["tipo_apoyo"]) for p in programas]
    # 3. Two programs with the same type of aid and period are one score: it is saved once.
    guardadas: set[tuple[str, str, str]] = set()
    for fila in filas:
        clave = (motor.normalizar_tipo(fila["tipo_apoyo"]), fila["periodo_inicio"], fila["periodo_fin"])
        if clave not in guardadas:
            guardadas.add(clave)
            historial.agregar(historial.nuevo_calculo(str(sesion.claims.organizacion_id), fila, clave[0], causa))
    return filas
