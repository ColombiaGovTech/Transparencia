from typing import Any

from fastapi import APIRouter, Depends

from ...nucleo import datos
from ...nucleo.claims import Claims
from ...nucleo.sesion import claims_actuales

router = APIRouter(tags=["auditoria"])


@router.get("/eventos")
def eventos(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Auditoría de la organización de la sesión (solo administradores)."""
    with datos.sesion(claims) as s:
        filas = s.repo("auditoria").listar_auditoria()
    return {"datos": filas, "total": len(filas)}
