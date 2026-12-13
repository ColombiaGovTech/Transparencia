from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from ...nucleo import datos
from ...nucleo.claims import SIN_CLAIMS, Claims
from ...nucleo.datos import esquema
from ...nucleo.lectura import errores_http
from ...nucleo.sesion import claims_actuales
from . import contrato, reglas

router = APIRouter(tags=["oferta"])


@router.get("/ofertas")
def listar_ofertas(
    response: Response, foco: str | None = None, nivel: str | None = None, ciudad: str | None = None,
    entidad: str | None = None, texto: str | None = None, estado: str | None = None, sismo: bool = False,
) -> dict[str, Any]:
    """Catálogo de ofertas de apoyo, con filtros. Sin sesión: datos públicos con su fuente, nunca personales.

    Es la oferta institucional pública y la base de "Oferta para mí" (ADR 0016).
    """
    filtros = {k: v for k, v in {"foco": foco, "nivel": nivel, "ciudad": ciudad, "entidad": entidad, "texto": texto,
                                  "estado": estado, "sismo": sismo}.items() if v}
    with errores_http(), datos.sesion(SIN_CLAIMS) as s:
        filas = contrato.listar_ofertas(s, filtros)
        entidades = contrato.entidades_con_oferta(s, estado or "publicada")
    response.headers["cache-control"] = "public, max-age=300"
    return {
        "datos": filas, "total": len(filas), "corte": contrato.CORTE_DEL_CATALOGO,
        "focos": reglas.ETIQUETAS_FOCO, "niveles": reglas.ETIQUETAS_NIVEL,
        "ciudades": [c.title() for c in reglas.CIUDADES], "entidades": entidades,
    }


@router.get("/ofertas/{codigo}")
def obtener_oferta(codigo: str, response: Response) -> dict[str, Any]:
    """Una oferta con su detalle completo, su fuente y su fecha de consulta. Sin sesión."""
    response.headers["cache-control"] = "public, max-age=300"
    with errores_http(), datos.sesion(SIN_CLAIMS) as s:
        oferta = contrato.obtener_oferta(s, codigo)
    if oferta is None:
        raise HTTPException(status_code=404, detail="No encontrado.")
    return oferta


@router.get("/negocios/{negocio_id}/posibles")
def posibles(negocio_id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Ofertas donde el negocio es posible elegible, con motivos y lo que falta confirmar. Es una propuesta."""
    with errores_http(), datos.sesion(claims) as s:
        cruces = contrato.ofertas_posibles_para(s, negocio_id)
        ofertas = {c["oferta_codigo"]: contrato.obtener_oferta(s, c["oferta_codigo"]) for c in cruces}
    return {"datos": [{**c, "oferta": ofertas[c["oferta_codigo"]]} for c in cruces], "total": len(cruces)}


class AvisoNuevo(BaseModel):
    oferta_codigo: str = Field(min_length=1, max_length=40)
    negocio_id: UUID


class Anulacion(BaseModel):
    motivo: str = Field(min_length=3, max_length=500)


_AVISO = esquema.tabla("aviso_oferta")


@router.get("/avisos")
def listar_avisos(negocio_id: UUID | None = None, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Avisos confirmados vigentes que la sesión puede ver."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.listar_avisos(s, negocio_id)
    return {"datos": [esquema.proyectar(_AVISO, f) for f in filas], "total": len(filas)}


@router.post("/avisos", status_code=201)
def confirmar_aviso(cuerpo: AvisoNuevo, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Una persona de la entidad confirma el "posible elegible". 409 si las reglas ya no lo proponen."""
    with errores_http(), datos.sesion(claims) as s:
        fila = contrato.confirmar_aviso(s, cuerpo.oferta_codigo, cuerpo.negocio_id)
    return esquema.proyectar(_AVISO, fila)


@router.post("/avisos/{aviso_id}/anular")
def anular_aviso(aviso_id: UUID, cuerpo: Anulacion, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Anula un aviso con motivo. Nada se borra."""
    with errores_http(), datos.sesion(claims) as s:
        fila = contrato.anular_aviso(s, aviso_id, cuerpo.motivo)
    return esquema.proyectar(_AVISO, fila)
