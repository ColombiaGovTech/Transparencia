from typing import Any

from fastapi import Depends, Response

from ...nucleo import datos
from ...nucleo.claims import SIN_CLAIMS, Claims
from ...nucleo.lectura import errores_http, router_de_lectura
from ...nucleo.sesion import claims_actuales
from . import contrato

router = router_de_lectura("observatorio", {"zonas": "zona"})


# Edad máxima del corte en la caché de Cloudflare y del navegador: un intervalo de regeneración
# (ADR 0010). Una cifra puede tener hasta dos intervalos: uno de generación y uno de caché.
INTERVALO_SEGUNDOS = 60


@router.get("/cifras")
def cifras(response: Response) -> dict[str, Any]:
    """Cifras públicas por zona, sin sesión: solo agregados con al menos 5 personas distintas (ADR 0008).

    Es la única ruta de la API que no pide sesión. No devuelve datos personales, puntajes,
    ubicación exacta ni identificadores. SIMULADO (issue 20): el corte real lo calcula la base.
    """
    with errores_http(), datos.sesion(SIN_CLAIMS) as s:
        corte = contrato.ultimo_corte(s)
        filas = contrato.cifras_por_zona(s)
    response.headers["cache-control"] = f"public, max-age={INTERVALO_SEGUNDOS}"
    ciudades = [
        {"ciudad": c["ciudad"], **{m: (v["valor"] if v["valor"] is not None else v["etiqueta"]) for m, v in c["cifras"].items()},
         "desgloses": {d: [{"categoria": f["categoria"], "valor": f["valor"] if f["valor"] is not None else f["etiqueta"]} for f in filas]
                       for d, filas in c.get("desgloses", {}).items()}}
        for c in corte.get("ciudades", [])
    ]
    return {
        "datos": filas, "total": len(filas), "ciudades": ciudades, "k": corte["k"],
        "generado_en": corte["generado_en"], "version": corte["version"], "geometria": corte.get("geometria"),
        "simulado": True,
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
