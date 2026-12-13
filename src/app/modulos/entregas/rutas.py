from datetime import date
from typing import Any
from uuid import UUID

from fastapi import Depends, Header
from pydantic import BaseModel

from ...nucleo import datos
from ...nucleo.claims import Claims
from ...nucleo.datos import esquema
from ...nucleo.lectura import errores_http, router_de_lectura
from ...nucleo.sesion import claims_actuales
from . import contrato

router = router_de_lectura(
    "entregas", {"programas": "programa", "jornadas": "jornada", "entregas": "entrega"}
)


def _entrega(fila: dict[str, Any]) -> dict[str, Any]:
    return esquema.proyectar("entrega", fila)


class JornadaEntrada(BaseModel):
    programa_id: UUID
    zona_codigo: str
    nombre: str
    fecha: date


@router.post("/jornadas", status_code=201)
def crear_jornada(entrada: JornadaEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """La entidad crea una jornada en una zona. SIMULADO (issue 18)."""
    with errores_http(), datos.sesion(claims) as s:
        fila = contrato.crear_jornada(
            s, programa_id=entrada.programa_id, zona_codigo=entrada.zona_codigo, nombre=entrada.nombre, fecha=entrada.fecha
        )
    return esquema.proyectar("jornada", fila)


@router.get("/jornadas/{id}/candidatos")
def candidatos(id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Candidatos de la zona, de menor a mayor probabilidad de recepción previa. Nadie queda excluido."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.candidatos_de_jornada(s, id)
    return {"datos": filas, "total": len(filas), "simulado": True}


class InclusionEntrada(BaseModel):
    beneficiario_ids: list[UUID]


@router.post("/jornadas/{id}/entregas", status_code=201)
def incluir(id: UUID, entrada: InclusionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Incluye beneficiarios en la jornada: una entrega programada por cada uno. SIMULADO (issue 18)."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.incluir_en_jornada(s, id, entrada.beneficiario_ids)
    return {"datos": [_entrega(f) for f in filas], "total": len(filas), "simulado": True}


class EntregadorEntrada(BaseModel):
    entregador_id: UUID


@router.post("/entregas/{id}/entregador")
def asignar(id: UUID, entrada: EntregadorEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Asigna el entregador responsable; la entrega pasa a asignada. SIMULADO (issue 18)."""
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.asignar_entregador(s, id, entrada.entregador_id))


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
