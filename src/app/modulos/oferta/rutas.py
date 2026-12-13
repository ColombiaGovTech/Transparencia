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
    response.headers["cache-control"] = "public, max-age=60"  # una oferta recién publicada aparece en un minuto
    return {
        "datos": filas, "total": len(filas), "corte": contrato.CORTE_DEL_CATALOGO,
        "focos": reglas.ETIQUETAS_FOCO, "niveles": reglas.ETIQUETAS_NIVEL,
        "ciudades": [c.title() for c in reglas.CIUDADES], "entidades": entidades,
    }


@router.get("/ofertas/{codigo}")
def obtener_oferta(codigo: str, response: Response) -> dict[str, Any]:
    """Una oferta con su detalle completo, su fuente y su fecha de consulta. Sin sesión."""
    response.headers["cache-control"] = "public, max-age=60"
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


# ------------------------------------------------- oferta publicada por la entidad (ADR 0024)

# Opciones del formulario de oferta de la entidad: tipos, alcances, sectores y canales (ADR 0024).
_OPCIONES: dict[str, Any] = {
    "focos": reglas.ETIQUETAS_FOCO, "alcances": contrato.ALCANCES,
    "sectores": {"todos": "todos los sectores", **reglas.ETIQUETAS_SECTOR},
    "canales_acceso": contrato.CANALES_ACCESO, "canales_contacto": contrato.CANALES_CONTACTO,
    "formalidades": list(contrato.FORMALIDADES),
}


class OfertaNueva(BaseModel):
    nombre: str = Field(min_length=3, max_length=200)
    descripcion: str | None = Field(default=None, max_length=2000)
    foco: str
    monto_texto: str | None = Field(default=None, max_length=500)
    requisitos: str | None = Field(default=None, max_length=2000)
    formalidad_minima: str
    requiere_rud: str
    vinculo_sismo: str
    alcance: list[str] = Field(min_length=1, max_length=10)
    sectores: list[str] = Field(min_length=1, max_length=10)
    canal_acceso: str
    url_fuente: str = Field(min_length=8, max_length=500)
    contacto_canal: str
    contacto_valor: str = Field(min_length=3, max_length=300)
    contacto_horario: str | None = Field(default=None, max_length=200)
    fecha_cierre: str | None = None
    publicar: bool = False


@router.get("/propias")
def ofertas_propias(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """La oferta de la organización de la sesión, con borradores, cerradas y anuladas, y las opciones del formulario."""
    with errores_http(), datos.sesion(claims) as s:
        filas = contrato.ofertas_de_mi_organizacion(s)
    return {"datos": filas, "total": len(filas), "opciones": _OPCIONES}


@router.post("/propias", status_code=201)
def crear_oferta_propia(cuerpo: OfertaNueva, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """La entidad crea su oferta, en borrador o publicada. El contacto institucional es obligatorio."""
    valores = cuerpo.model_dump(exclude={"publicar"})
    with errores_http(), datos.sesion(claims) as s:
        return contrato.crear_oferta(s, valores, publicar=cuerpo.publicar)


@router.post("/propias/{codigo}/publicar")
def publicar_oferta_propia(codigo: str, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Publica un borrador de la organización."""
    with errores_http(), datos.sesion(claims) as s:
        return contrato.publicar_oferta(s, codigo)


@router.post("/propias/{codigo}/cerrar")
def cerrar_oferta_propia(codigo: str, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Cierra una oferta de la organización: sigue visible como cerrada."""
    with errores_http(), datos.sesion(claims) as s:
        return contrato.cerrar_oferta(s, codigo)


@router.post("/propias/{codigo}/anular")
def anular_oferta_propia(codigo: str, cuerpo: Anulacion, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Anula una oferta de la organización con motivo, por ejemplo para corregirla. Nada se borra."""
    with errores_http(), datos.sesion(claims) as s:
        return contrato.anular_oferta(s, codigo, cuerpo.motivo)
