from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ...nucleo import datos
from ...nucleo.claims import Claims
from ...nucleo.lectura import errores_http
from ...nucleo.sesion import claims_actuales
from . import contrato

router = APIRouter(tags=["conciliacion"])

_PRIVADO = ("registro_ayuda_id", "organizacion_id")  # ids internos: la pantalla pide el detalle por la coincidencia


@router.get("/importaciones/{id}/coincidencias")
def coincidencias(id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Coincidencias de una importación con el padrón de la entidad, con su banda. SIMULADO (issue 16)."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.buscar_coincidencias(s, id)
    return {"datos": [{k: v for k, v in f.items() if k not in _PRIVADO} for f in filas], "total": len(filas), "simulado": True}


class ResolucionEntrada(BaseModel):
    resolucion: Literal["confirmada", "rechazada"]


@router.post("/coincidencias/{id}/resolucion")
def resolver(id: UUID, entrada: ResolucionEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Una persona de la entidad confirma o rechaza la coincidencia (regla 1). SIMULADO (issue 16)."""
    with errores_http(), datos.sesion(claims) as s:
        fila = contrato.resolver_coincidencia(s, id, entrada.resolucion)
    return {k: v for k, v in fila.items() if k not in _PRIVADO}


@router.get("/senales-registro-ciudadano")
def senales_de_registro_ciudadano(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Registros ciudadanos que podrían ser los de personas que la entidad ya conoce. SIMULADO (issue 16).

    Solo la clase ("posible duplicado" o "posible complemento"), la señal y el identificador con que la
    entidad puede tomar el registro (`POST /api/identidad/tomas`); ningún dato personal.
    """
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.senales_de_registro_ciudadano(s)
    return {"datos": filas, "total": len(filas), "simulado": True}


@router.get("/coincidencias/{id}")
def detalle_coincidencia(id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Detalle comparativo de una coincidencia propia de la entidad (CA-8, #16)."""
    with errores_http(), datos.sesion(claims) as s:
        return contrato.detalle_de_coincidencia(s, id)


@router.get("/umbrales")
def consultar_umbrales(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Umbrales de conciliación vigentes para la organización (CA-7, #16)."""
    with errores_http(), datos.sesion(claims) as s:
        return contrato.umbrales_vigentes(s)


class UmbralesEntrada(BaseModel):
    muy_alta: float
    media: float


@router.put("/umbrales")
def actualizar_umbrales(entrada: UmbralesEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Actualiza los umbrales de bandas muy alta y media de la organización (CA-7, #16)."""
    with errores_http(), datos.sesion(claims) as s:
        return contrato.cambiar_umbrales(s, muy_alta=entrada.muy_alta, media=entrada.media)
