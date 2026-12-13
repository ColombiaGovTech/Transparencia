import json
from typing import Any
from uuid import UUID

from fastapi import Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from ...nucleo import datos, simulacion
from ...nucleo.claims import Claims
from ...nucleo.datos.protocolo import NoEncontrado, ValorInvalido
from ...nucleo.lectura import errores_http, router_de_lectura
from ...nucleo.sesion import claims_actuales
from . import contrato
from .limites import MAX_BYTES_ARCHIVO, MENSAJE_TAMANO

router = router_de_lectura("ingesta", {"registros-ayuda": "registro_ayuda"})

LIMITE_DEL_ARCHIVO = MAX_BYTES_ARCHIVO  # 10 MiB: los archivos grandes los procesará el proceso trabajador (issue 15)


def _leer(archivo: UploadFile) -> bytes:
    contenido = archivo.file.read(LIMITE_DEL_ARCHIVO + 1)
    if len(contenido) > LIMITE_DEL_ARCHIVO:
        raise HTTPException(status_code=413, detail=MENSAJE_TAMANO)
    return contenido


def _mapeo_de(texto: str | None) -> dict[str, Any] | None:
    """El mapeo que la persona dejó: un objeto JSON {columna: campo o null}. Vacío es sin cambios."""
    if texto is None or not texto.strip():
        return None
    try:
        mapeo = json.loads(texto)
    except ValueError:
        raise ValorInvalido(contrato.MENSAJE_MAPEO_INVALIDO) from None
    if not isinstance(mapeo, dict):
        raise ValorInvalido(contrato.MENSAJE_MAPEO_INVALIDO)
    return mapeo


@router.post("/previsualizaciones")
def previsualizar(
    archivo: UploadFile = File(...),
    hoja: str | None = Form(None),
    primera_fila_es_encabezado: bool | None = Form(None),
    mapeo: str | None = Form(None),
    claims: Claims = Depends(claims_actuales),
) -> dict[str, Any]:
    """Formato, encabezados, mapeo propuesto y filas con problemas, sin guardar nada.

    La persona puede elegir la hoja, decir si la primera fila es el encabezado y cambiar el mapeo
    (`mapeo` es un objeto JSON {columna: campo o null}). Devuelve la forma de las celdas (dígitos como 9,
    letras como a), nunca su contenido. SIMULADO (issue 15).
    """
    contenido = _leer(archivo)
    with errores_http(), datos.sesion(claims) as s:
        return contrato.previsualizar_importacion(
            s, nombre_archivo=archivo.filename or "", contenido=contenido, hoja=hoja or None,
            primera_fila_es_encabezado=primera_fila_es_encabezado, mapeo=_mapeo_de(mapeo),
        )


@router.post("/importaciones", status_code=201)
def importar(
    archivo: UploadFile = File(...),
    certeza_fuente: float = Form(...),
    hoja: str | None = Form(None),
    primera_fila_es_encabezado: bool | None = Form(None),
    mapeo: str | None = Form(None),
    confirmar_repeticion: bool = Form(False),
    claims: Claims = Depends(claims_actuales),
) -> dict[str, Any]:
    """Una persona de la entidad confirma la importación: guarda las filas listas y resume el resto.

    Guarda con el mapeo que la persona dejó. Repetir el mismo archivo con las mismas decisiones no duplica
    registros; con otro mapeo o certeza es un conflicto (se descarta y se vuelve a cargar). El mismo
    contenido con otro nombre pide `confirmar_repeticion`. SIMULADO (issue 15).
    """
    contenido = _leer(archivo)
    with errores_http(), datos.sesion(claims) as s:
        importacion = contrato.confirmar_importacion(
            s, nombre_archivo=archivo.filename or "", contenido=contenido, certeza_fuente=certeza_fuente,
            hoja=hoja or None, primera_fila_es_encabezado=primera_fila_es_encabezado, mapeo=_mapeo_de(mapeo),
            confirmar_repeticion=confirmar_repeticion,
        )
        resumen = contrato.resumen_importacion(s, importacion) or {}
    return {"importacion_id": str(importacion), "simulado": True, **{k: v for k, v in resumen.items() if k != "importacion_id"}}


@router.get("/importaciones/{id}")
def resumen_de_importacion(id: UUID, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Qué se leyó, qué se guardó y qué filas quedaron con problemas, sin datos personales. SIMULADO (issue 15).

    Solo las personas de una entidad lo leen: un comerciante o un entregador de la misma organización recibe 403.
    """
    with errores_http(), datos.sesion(claims) as s:
        simulacion.exigir_entidad(s, "Ver una importación")
        encontrado = contrato.resumen_importacion(s, id)
        if encontrado is None:
            raise NoEncontrado("La importación no existe o la sesión no puede verla.")
    return {**encontrado, "simulado": True}


class DescarteEntrada(BaseModel):
    motivo: str


@router.post("/importaciones/{id}/descarte")
def descartar(id: UUID, entrada: DescarteEntrada, claims: Claims = Depends(claims_actuales)) -> dict[str, Any]:
    """Una persona de la entidad descarta la importación; si estaba guardada, sus registros se anulan. SIMULADO (issue 15)."""
    with errores_http(), datos.sesion(claims) as s:
        descartada = contrato.descartar_importacion(s, id, entrada.motivo)
    return {**descartada, "simulado": True}
