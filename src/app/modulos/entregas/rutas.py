from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Header, Query
from pydantic import BaseModel, Field

from ...nucleo import datos
from ...nucleo.claims import Claims
from ...nucleo.datos import esquema
from ...nucleo.lectura import errores_http, router_de_lectura
from ...nucleo.sesion import claims_actuales
from . import contrato

Nombre = Annotated[str, Field(min_length=1, max_length=200)]
Motivo = Annotated[str, Field(min_length=1, max_length=500)]

router = router_de_lectura(
    "entregas", {"programas": "programa", "jornadas": "jornada", "entregas": "entrega"}
)


def _entrega(fila: dict[str, Any]) -> dict[str, Any]:
    return esquema.proyectar("entrega", fila)


class ProgramaEntrada(BaseModel):
    nombre: Nombre
    tipo_apoyo: Nombre
    periodo_inicio: date
    periodo_fin: date


@router.post("/programas", status_code=201)
def crear_programa(entrada: ProgramaEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """La entidad crea un programa con su periodo; el puntaje usa ese periodo (CA-13, CL-8)."""
    with errores_http(), datos.sesion(claims) as s:
        fila = contrato.crear_programa(
            s, nombre=entrada.nombre, tipo_apoyo=entrada.tipo_apoyo,
            periodo_inicio=entrada.periodo_inicio, periodo_fin=entrada.periodo_fin,
        )
    return esquema.proyectar("programa", fila)


class JornadaEntrada(BaseModel):
    programa_id: UUID
    zona_codigo: str = Field(min_length=1, max_length=40)
    nombre: Nombre
    fecha: date


@router.post("/jornadas", status_code=201)
def crear_jornada(entrada: JornadaEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """La entidad crea una jornada en una zona de la malla, para uno de sus programas."""
    with errores_http(), datos.sesion(claims) as s:
        fila = contrato.crear_jornada(
            s, programa_id=entrada.programa_id, zona_codigo=entrada.zona_codigo, nombre=entrada.nombre, fecha=entrada.fecha
        )
    return esquema.proyectar("jornada", fila)


@router.get("/jornadas/{id}/candidatos")
def candidatos(
    id: UUID, tipo_apoyo: str | None = Query(default=None, max_length=200), claims: Claims = Depends(claims_actuales)
) -> dict[str, Any]:
    """Candidatos de la zona, de menor a mayor probabilidad del tipo de apoyo pedido. Nadie queda excluido.

    Sin `tipo_apoyo`, el del programa de la jornada. Cada candidato trae motivos, necesidad y,
    si aplica, la advertencia de otra jornada abierta (no bloquea).
    """
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.candidatos_de_jornada(s, id, tipo_apoyo=tipo_apoyo)
    respuesta: dict[str, Any] = {"datos": filas, "total": len(filas)}
    if not filas:
        respuesta["mensaje"] = contrato.MENSAJE_SIN_CANDIDATOS
    return respuesta


class InclusionEntrada(BaseModel):
    beneficiario_ids: list[UUID]


@router.post("/jornadas/{id}/entregas", status_code=201)
def incluir(id: UUID, entrada: InclusionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Incluye beneficiarios en la jornada: una entrega programada por cada uno, sin justificación."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.incluir_en_jornada(s, id, entrada.beneficiario_ids)
    return {"datos": [_entrega(f) for f in filas], "total": len(filas)}


class CancelacionEntrada(BaseModel):
    motivo: Motivo


@router.post("/jornadas/{id}/cancelacion")
def cancelar_jornada(id: UUID, entrada: CancelacionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Cancela la jornada con motivo: anula las entregas que no salieron a ruta y lista las que siguen (CA-15, CL-10)."""
    with errores_http(), datos.sesion(claims) as s:
        r = contrato.cancelar_jornada(s, id, entrada.motivo)
    return {"jornada": esquema.proyectar("jornada", r["jornada"]), "anuladas": r["anuladas"], "siguen": r["siguen"]}


class EntregadorEntrada(BaseModel):
    entregador_id: UUID


@router.post("/entregas/{id}/entregador")
def asignar(id: UUID, entrada: EntregadorEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Asigna el entregador responsable; la entrega pasa a asignada."""
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.asignar_entregador(s, id, entrada.entregador_id))


class AsignacionEntrada(BaseModel):
    entrega_ids: list[UUID]
    entregador_id: UUID


@router.post("/asignaciones")
def asignar_varias(entrada: AsignacionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Asigna un entregador a varias entregas: cada una con su evento; si una falla, no se asigna ninguna (CA-6)."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.asignar_entregador_a_varias(s, entrada.entrega_ids, entrada.entregador_id)
    return {"datos": [_entrega(f) for f in filas], "total": len(filas)}


class RetiroEntrada(BaseModel):
    motivo: str | None = Field(default=None, max_length=500)


@router.post("/entregas/{id}/retiro")
def quitar(id: UUID, entrada: RetiroEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Quita a un beneficiario de la jornada: la entrega se anula sin borrarse, sin pedir justificación (CA-4)."""
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.quitar_de_jornada(s, id, entrada.motivo))


@router.get("/mis-entregas")
def mis_entregas(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Las entregas del entregador de la sesión: jornada, apoyo, negocio y situación; sin puntajes (CA-7, CA-9)."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.mis_entregas(s)
    return {"datos": filas, "total": len(filas)}


class EstadoEntrada(BaseModel):
    estado: str


@router.post("/entregas/{id}/estado")
def cambiar_estado(id: UUID, entrada: EstadoEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Cambia el estado de la entrega (el entregador, solo las suyas). SIMULADO (issue 19)."""
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.cambiar_estado(s, id, entrada.estado))


class ConfirmacionEntrada(BaseModel):
    codigo_qr: str
    aceptacion_beneficiario: bool = True


@router.post("/entregas/{id}/confirmacion")
def confirmar(
    id: UUID,
    entrada: ConfirmacionEntrada,
    claims: Claims = Depends(claims_actuales),
    clave: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    """Confirma la entrega con el QR del beneficiario presente. Con la misma `Idempotency-Key` repetir no duplica.

    QR inexistente, 422; QR revocado, 403; QR de otro beneficiario o entrega ya confirmada, 409.
    SIMULADO (issues 19 y 25).
    """
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.confirmar_con_qr(
            s, id, entrada.codigo_qr, clave_idempotencia=clave, aceptacion_beneficiario=entrada.aceptacion_beneficiario,
        ))
