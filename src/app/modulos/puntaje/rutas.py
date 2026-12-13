from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from ...nucleo import datos
from ...nucleo.claims import Claims
from ...nucleo.lectura import errores_http
from ...nucleo.sesion import claims_actuales
from . import contrato

router = APIRouter(tags=["puntaje"])


@router.get("/beneficiarios/{id}")
def puntaje_del_beneficiario(
    id: UUID, tipo_apoyo: str, programa_id: UUID, claims: Claims = Depends(claims_actuales)
) -> dict[str, Any]:
    """Probabilidad de recepción previa de un tipo de apoyo, con sus motivos. Solo entidades autorizadas.

    El periodo es el del programa. El tipo de apoyo debe ser el de algún programa de la entidad (422 si no).
    Las columnas son las de `contrato.COLUMNAS`: la probabilidad
    (de 0 a 1), sus motivos propios y una sola línea agregada de "evidencia de otra entidad".
    El valor es una estimación: el campo `aviso` lo dice y aclara que un valor bajo no prueba nada.
    Un comerciante o un entregador recibe 403; el puntaje no sale en ninguna ruta pública.
    """
    with errores_http(), datos.sesion(claims) as s:
        fila = contrato.puntaje_de(s, id, tipo_apoyo, programa_id)
    if fila is None:
        raise HTTPException(status_code=404, detail="No encontrado.")
    return fila
