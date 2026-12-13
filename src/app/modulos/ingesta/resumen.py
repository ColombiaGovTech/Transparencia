"""Resumen de cada importación, contrastado con lo que de verdad quedó guardado.

PENDIENTE-REVISION (issue 03): las tablas `importacion` y `parte_importacion` no existen todavía, así que el
resumen vive en la memoria del proceso (`nucleo/simulacion.py`), fuera de la transacción de la base. Una
reversión de la transacción no lo deshace. Para que no mienta, cada cambio de estado conserva debajo la
versión anterior y una versión solo vale si los registros guardados la respaldan:

- `confirmada` vale si existe el registro testigo (el primero que guardó la importación);
- `descartada` vale si ese registro está anulado (o si no había ninguno: una subida descartada);
- `subida` vale siempre, salvo la que nace en la misma transacción que una confirmación directa (sin vista
  previa): esa lleva el mismo registro testigo y vale solo si existe.

Si la versión de arriba no está respaldada (la transacción que la escribió se revirtió), se lee la anterior
y la siguiente escritura la reemplaza. El hecho de auditoría `importacion.subir` y el descarte de una subida
sin registros no tienen testigo (la auditoría solo la lee el módulo `auditoria`); los cierra la tabla
`importacion`.
"""

from __future__ import annotations

import copy
from typing import Any
from uuid import UUID

from ...nucleo import simulacion
from ...nucleo.datos.protocolo import Sesion
from . import guardado

# --- CONSTANTS ------------------------------------------------------------

ESTADO_SUBIDA = "subida"
ESTADO_CONFIRMADA = "confirmada"
ESTADO_DESCARTADA = "descartada"
CLAVE_ANTERIOR = "_anterior"
CLAVE_TESTIGO = "registro_testigo"
CLAVES_INTERNAS_DEL_RESUMEN = frozenset({"organizacion_id", "suma_de_verificacion", CLAVE_ANTERIOR, CLAVE_TESTIGO})
PRIMERA_GENERACION = 0


# --- HELPERS --------------------------------------------------------------

# True when the saved records back what this version of the summary says.
def _respaldada(sesion: Sesion, version: dict[str, Any]) -> bool:
    testigo = version.get(CLAVE_TESTIGO)
    registro = None if testigo is None else sesion.repo("ingesta").obtener(guardado.TABLA_DE_REGISTROS, testigo)
    # 1. An upload saved no record yet, so there is nothing to check it against, unless it was born with a save.
    if version["estado"] == ESTADO_SUBIDA:
        return testigo is None or registro is not None
    # 2. A confirmed import needs its first record to exist.
    if version["estado"] == ESTADO_CONFIRMADA:
        return registro is not None
    # 3. A discarded one needs that record annulled; without a witness it was an upload that never saved anything.
    return testigo is None or (registro is not None and registro["anulado_en"] is not None)


# Latest version of a stored summary that the records back, with its older versions underneath, or None.
def _version_respaldada(sesion: Sesion, version: dict[str, Any] | None) -> dict[str, Any] | None:
    while version is not None:
        if _respaldada(sesion, version):
            return version
        version = version.get(CLAVE_ANTERIOR)
    return None


# --- MAIN -----------------------------------------------------------------

# The summary in force of an import of the organization (a copy), or None if there is none or it is another's.
def vigente(sesion: Sesion, organizacion_id: UUID | str, importacion_id: UUID | str) -> dict[str, Any] | None:
    with simulacion.lock:
        almacenado = simulacion.importaciones.get(str(importacion_id))
        if almacenado is None or almacenado["organizacion_id"] != str(organizacion_id):
            return None
        copia = copy.deepcopy(almacenado)
    return _version_respaldada(sesion, copia)


# Stores a summary: a change of state keeps the version in force underneath; repeating a state replaces it.
def publicar(sesion: Sesion, importacion_id: UUID | str, resumen: dict[str, Any]) -> None:
    nuevo = copy.deepcopy(resumen)
    nuevo.pop(CLAVE_ANTERIOR, None)
    actual = vigente(sesion, nuevo["organizacion_id"], importacion_id)
    if actual is not None:
        base = actual.get(CLAVE_ANTERIOR) if actual["estado"] == nuevo["estado"] else actual
        if base is not None:
            nuevo[CLAVE_ANTERIOR] = base
    with simulacion.lock:
        simulacion.importaciones[str(importacion_id)] = nuevo


# The import of a file in force: the first generation that is not discarded, and its summary (None if new).
def importacion_vigente(
    sesion: Sesion, organizacion_id: UUID, nombre_archivo: str, suma: str, hoja: str | None
) -> tuple[UUID, dict[str, Any] | None]:
    generacion = PRIMERA_GENERACION
    while True:
        importacion_id = guardado.id_de_importacion(organizacion_id, nombre_archivo, suma, hoja, generacion)
        resumen = vigente(sesion, organizacion_id, importacion_id)
        if resumen is None or resumen["estado"] != ESTADO_DESCARTADA:
            return importacion_id, resumen
        generacion += 1


# A confirmed import of the organization with the same checksum and sheet, if there is one (CL-13).
def confirmada_con_la_misma_suma(
    sesion: Sesion, organizacion_id: UUID, suma: str, hoja: str | None
) -> dict[str, Any] | None:
    with simulacion.lock:
        candidatas = [
            clave
            for clave, resumen in simulacion.importaciones.items()
            if resumen["organizacion_id"] == str(organizacion_id)
            and resumen["suma_de_verificacion"] == suma
            and resumen["hoja"] == hoja
        ]
    for clave in candidatas:
        resumen = vigente(sesion, organizacion_id, clave)
        if resumen is not None and resumen["estado"] == ESTADO_CONFIRMADA:
            return resumen
    return None


# Summary without the keys that are only for the server.
def publico(resumen: dict[str, Any]) -> dict[str, Any]:
    return {clave: valor for clave, valor in resumen.items() if clave not in CLAVES_INTERNAS_DEL_RESUMEN}
