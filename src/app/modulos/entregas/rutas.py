from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Header, HTTPException, Query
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


@router.get("/jornadas/{id}/entregas")
def lista_de_la_jornada(id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Las entregas de la jornada para la entidad, en el orden de la lista y con la marca de entregador desactivado (CA-22)."""
    if not claims.es_de_entidad:
        raise HTTPException(status_code=403, detail="La lista de la jornada es de la entidad.")
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.lista_de_jornada(s, id)
    return {"datos": [_entrega(f) for f in filas], "total": len(filas)}


class EstadoEntrada(BaseModel):
    estado: str


@router.post("/entregas/{id}/estado")
def cambiar_estado(
    id: UUID,
    entrada: EstadoEntrada,
    claims: Claims = Depends(claims_actuales),
    clave: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    """Cambia el estado de la entrega (el entregador, solo las suyas). Con la misma `Idempotency-Key` repetir no duplica.

    Una transición que el diagrama no contempla, 409; pasar a confirmada por aquí, 403 (solo el QR confirma).
    SIMULADO (issue 19): el historial y las claves viven en memoria.
    """
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.cambiar_estado(s, id, entrada.estado, clave_idempotencia=clave))


class EscaneoEntrada(BaseModel):
    codigo_qr: str


@router.post("/entregas/{id}/escaneo")
def escanear(id: UUID, entrada: EscaneoEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Valida el QR sin confirmar y devuelve solo negocio, apoyo y entidad (CA-3). El código viaja en el cuerpo, no en la dirección.

    QR de otro beneficiario o desconocido, 409 con "Este QR no corresponde a esta entrega."; revocado, 403 con
    "Este QR ya no es válido."; entrega ya confirmada, 409; entrega que no va en camino ni reportada, 409.
    """
    with errores_http(), datos.sesion(claims) as s:
        return contrato.escanear_qr(s, id, entrada.codigo_qr)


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

    QR de otro beneficiario o desconocido, 409; revocado, 403; entrega ya confirmada, 409. Los textos son
    los de `/escaneo`. Si el beneficiario no acepta (`aceptacion_beneficiario` falso) la entrega queda observada.
    SIMULADO (issues 19 y 25).
    """
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.confirmar_con_qr(
            s, id, entrada.codigo_qr, clave_idempotencia=clave, aceptacion_beneficiario=entrada.aceptacion_beneficiario,
        ))


class AlternativaEntrada(BaseModel):
    motivo: str
    nota: str


@router.post("/entregas/{id}/confirmacion-alternativa")
def confirmar_sin_qr(
    id: UUID,
    entrada: AlternativaEntrada,
    claims: Claims = Depends(claims_actuales),
    clave: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    """Procedimiento alternativo sin QR (sin_telefono, sin_qr o qr_ilegible, con nota breve): la entrega queda observada, nunca confirmada (CA-14)."""
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.confirmar_sin_qr(
            s, id, motivo=entrada.motivo, nota=entrada.nota, clave_idempotencia=clave,
        ))


@router.get("/entregas/{id}/historial")
def historial(id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Los cambios de la entrega, del más antiguo al más reciente, con fecha, hora y autor (CA-12). Solo la entidad."""
    if not claims.es_de_entidad:
        raise HTTPException(status_code=403, detail="El historial de una entrega es de la entidad.")
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.historial_de_entrega(s, id)
    return {"datos": filas, "total": len(filas)}


class ResolucionEntrada(BaseModel):
    resultado: str
    motivo: str


@router.post("/entregas/{id}/resolucion")
def resolver(id: UUID, entrada: ResolucionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """La entidad resuelve una entrega observada con motivo: `se_sostiene` o `se_desestima` (CA-20)."""
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.resolver_observacion(s, id, resultado=entrada.resultado, motivo=entrada.motivo))


class ReasignacionEntrada(BaseModel):
    entregador_id: UUID
    motivo: str


@router.post("/entregas/{id}/reasignacion")
def reasignar(id: UUID, entrada: ReasignacionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Pasa a otro entregador una entrega en camino o reportada cuyo entregador se desactivó (CA-22)."""
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.reasignar_entrega(s, id, entrada.entregador_id, entrada.motivo))


@router.post("/entregas/{id}/cancelacion")
def cancelar(id: UUID, entrada: CancelacionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Cancela con motivo una entrega cuyo entregador se desactivó; se anula, no se borra (CA-22)."""
    with errores_http(), datos.sesion(claims) as s:
        return _entrega(contrato.cancelar_entrega(s, id, entrada.motivo))


@router.get("/mis-apoyos")
def mis_apoyos(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Los apoyos del comerciante de la sesión: entregas reportadas, confirmadas u observadas, sin puntajes (CA-19)."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.mis_apoyos(s)
    return {"datos": filas, "total": len(filas)}


class ObservacionEntrada(BaseModel):
    motivo: str
    nota: str


@router.post("/mis-apoyos/{id}/observacion")
def observar(
    id: UUID,
    entrada: ObservacionEntrada,
    claims: Claims = Depends(claims_actuales),
    clave: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    """"No recibí esta entrega" (`no_recibi`) o "Reportar un problema" (`problema`), con nota breve: la entrega pasa a observada (CA-13).

    Una entrega que no es del comerciante responde 404, como si no existiera (CL-8).
    """
    with errores_http(), datos.sesion(claims) as s:
        return contrato.observar_entrega(s, id, motivo=entrada.motivo, nota=entrada.nota, clave_idempotencia=clave)
