from typing import Any

from fastapi import Depends

from ...nucleo import datos
from ...nucleo.claims import SIN_CLAIMS, Claims
from ...nucleo.lectura import errores_http, router_de_lectura
from ...nucleo.sesion import claims_actuales
from . import contrato

router = router_de_lectura("observatorio", {"zonas": "zona"})


@router.get("/cifras")
def cifras() -> dict[str, Any]:
    """Cifras públicas por zona, sin sesión: solo agregados con al menos 5 personas distintas (ADR 0008).

    Es la única ruta de la API que no pide sesión. No devuelve datos personales, puntajes,
    ubicación exacta ni identificadores. SIMULADO (issue 20): el corte real lo calcula la base.
    """
    with errores_http(), datos.sesion(SIN_CLAIMS) as s:
        corte = contrato.ultimo_corte(s)
        filas = contrato.cifras_por_zona(s)
    return {
        "datos": filas, "total": len(filas), "k": corte["k"], "generado_en": corte["generado_en"],
        "version": corte["version"], "simulado": True,
    }


@router.post("/cortes", status_code=201)
def publicar_corte(claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Una entidad ordena un corte nuevo. Si la prueba de reidentificación falla, queda el último válido."""
    with errores_http(), datos.sesion(claims) as s:
        resultado = contrato.publicar_corte(s)
    corte = resultado["corte"]
    return {
        "publicado": resultado["publicado"], "problemas": resultado["problemas"],
        "generado_en": None if corte is None else corte["generado_en"],
    }
