from typing import Any

from fastapi import Depends, File, Form, HTTPException, UploadFile

from ...nucleo import datos
from ...nucleo.claims import Claims
from ...nucleo.lectura import errores_http, router_de_lectura
from ...nucleo.sesion import claims_actuales
from . import contrato

router = router_de_lectura("ingesta", {"registros-ayuda": "registro_ayuda"})

LIMITE_DEL_ARCHIVO = 10 * 1024 * 1024  # 10 MiB: los archivos grandes los procesará el proceso trabajador (issue 15)


def _leer(archivo: UploadFile) -> bytes:
    contenido = archivo.file.read(LIMITE_DEL_ARCHIVO + 1)
    if len(contenido) > LIMITE_DEL_ARCHIVO:
        raise HTTPException(status_code=413, detail="El archivo pasa de 10 MiB.")
    return contenido


@router.post("/previsualizaciones")
def previsualizar(archivo: UploadFile = File(...), claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Formato, encabezados, mapeo propuesto y filas con problemas, sin guardar nada.

    Devuelve la forma de las celdas (dígitos como 9, letras como a), nunca su contenido.
    SIMULADO (issue 15).
    """
    contenido = _leer(archivo)
    with errores_http(), datos.sesion(claims) as s:
        return contrato.previsualizar_archivo(s, nombre_archivo=archivo.filename or "", contenido=contenido)


@router.post("/importaciones", status_code=201)
def importar(
    archivo: UploadFile = File(...), certeza_fuente: float = Form(...), claims: Claims = Depends(claims_actuales)
) -> dict[str, Any]:
    """Importa un CSV o XLSX de la entidad: guarda las filas sin problemas y resume el resto.

    Repetir el mismo archivo no duplica registros. SIMULADO (issue 15).
    """
    contenido = _leer(archivo)
    with errores_http(), datos.sesion(claims) as s:
        importacion = contrato.importar_archivo(
            s, nombre_archivo=archivo.filename or "", contenido=contenido, certeza_fuente=certeza_fuente
        )
        resumen = contrato.resumen_importacion(s, importacion) or {}
    return {"importacion_id": str(importacion), "simulado": True, **{k: v for k, v in resumen.items() if k != "importacion_id"}}
