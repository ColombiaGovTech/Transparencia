"""Pruebas del proceso por partes: umbral, reanudación y una sola pasada por fila (issue [15] #15).

Datos ficticios generados en la prueba.
"""

from __future__ import annotations

import json
from uuid import UUID, uuid4

import pytest

from app.modulos.ingesta.analisis import analizar_archivo, preparar_importacion
from app.modulos.ingesta.trabajador import (
    ESTADO_EN_CURSO,
    ESTADO_TERMINADA,
    MODO_EN_PETICION,
    MODO_TRABAJADOR,
    AlmacenEnMemoria,
    AvanceDeImportacion,
    modo_de_proceso,
    procesar_importacion,
)
from app.modulos.ingesta.validacion import ESTADO_EXCLUIDA, FilaValidada

from .ayuda_ingesta import construir_csv

# --- CONSTANTS ------------------------------------------------------------

CERTEZA = 0.8
TOTAL_FILAS = 1_234
FILAS_POR_PARTE = 500
PARTES_ESPERADAS = 3
PARTE_QUE_FALLA = 1
ENCABEZADOS = ["Documento", "Nombre completo", "Celular", "Ciudad", "Tipo de apoyo", "Fecha"]
CIUDADES = ("Cali", "Pereira", "Manizales")
# The last row repeats the first one, so the duplicate sits in another part than its original.
POSICION_DUPLICADA = TOTAL_FILAS - 1


# --- HELPERS --------------------------------------------------------------

# Fictitious rows: unique documents and phones, one row without city, the last row a copy of the first.
def _filas() -> list[list[str]]:
    filas = [
        [f"10{numero:08d}", f"Persona Ficticia {numero}", f"310{numero:07d}", CIUDADES[numero % 3], "alimentos", "25/03/2026"]
        for numero in range(TOTAL_FILAS - 1)
    ]
    filas[7][3] = ""
    return [*filas, list(filas[0])]


# Prepared rows and mapping for the fictitious file, as the worker would receive them.
def _preparar() -> tuple[list[list[str]], object]:
    preparacion = preparar_importacion("grande.csv", construir_csv([ENCABEZADOS, *_filas()]), certeza_fuente=CERTEZA)
    assert preparacion.lista_para_procesar
    return preparacion.registros, preparacion.resultado.propuesta


# Store that dies once while saving one part, as a worker killed mid-run would.
class AlmacenQueFallaUnaVez(AlmacenEnMemoria):
    def __init__(self, parte_que_falla: int) -> None:
        super().__init__()
        self.parte_que_falla = parte_que_falla
        self.ya_fallo = False
        self.guardadas: list[int] = []

    # Raises the first time the chosen part is saved; afterwards behaves normally.
    def guardar_parte(self, avance: AvanceDeImportacion, parte: int, filas: list[FilaValidada]) -> None:
        if parte == self.parte_que_falla and not self.ya_fallo:
            self.ya_fallo = True
            raise RuntimeError("proceso interrumpido")
        self.guardadas.append(parte)
        super().guardar_parte(avance, parte, filas)


# --- THRESHOLD (CA-12) ----------------------------------------------------

# Up to 1,000 rows run inside the request; one more row goes to the worker.
def test_hasta_mil_filas_se_procesa_en_la_peticion() -> None:
    assert modo_de_proceso(1_000) == MODO_EN_PETICION
    assert modo_de_proceso(1_001) == MODO_TRABAJADOR


# --- PARTS ----------------------------------------------------------------

# Processing by parts gives the same rows, states and reasons as processing the whole file at once.
def test_por_partes_da_lo_mismo_que_en_una_sola_pasada() -> None:
    registros, propuesta = _preparar()
    almacen = AlmacenEnMemoria()
    importacion = uuid4()
    avance = procesar_importacion(importacion, registros, propuesta, CERTEZA, almacen, filas_por_parte=FILAS_POR_PARTE)
    completo = analizar_archivo("grande.csv", construir_csv([ENCABEZADOS, *_filas()]), certeza_fuente=CERTEZA)
    assert completo.informe is not None
    por_partes = almacen.filas_de(importacion)
    assert avance.numero_de_partes == PARTES_ESPERADAS and avance.estado == ESTADO_TERMINADA
    assert [(f.fila.indice, f.estado, f.motivos) for f in por_partes] == [
        (f.fila.indice, f.estado, f.motivos) for f in completo.informe.filas
    ]


# --- RESUME (CA-13) -------------------------------------------------------

# A run killed mid-way resumes after the last complete part; every row ends up saved exactly once.
def test_retoma_desde_la_ultima_parte_completa_sin_duplicar() -> None:
    registros, propuesta = _preparar()
    almacen = AlmacenQueFallaUnaVez(PARTE_QUE_FALLA)
    importacion = uuid4()
    with pytest.raises(RuntimeError):
        procesar_importacion(importacion, registros, propuesta, CERTEZA, almacen, filas_por_parte=FILAS_POR_PARTE)
    interrumpido = almacen.avance(importacion)
    assert interrumpido is not None and interrumpido.estado == ESTADO_EN_CURSO
    assert interrumpido.partes_completas == frozenset({0})
    # 1. Second run: part 0 is not saved again, parts 1 and 2 are.
    avance = procesar_importacion(importacion, registros, propuesta, CERTEZA, almacen, filas_por_parte=FILAS_POR_PARTE)
    assert almacen.guardadas == [0, 1, 2] and avance.estado == ESTADO_TERMINADA
    indices = [fila.fila.indice for fila in almacen.filas_de(importacion)]
    assert indices == list(range(1, TOTAL_FILAS + 1))
    # 2. A third run on a finished import saves nothing.
    procesar_importacion(importacion, registros, propuesta, CERTEZA, almacen, filas_por_parte=FILAS_POR_PARTE)
    assert almacen.guardadas == [0, 1, 2]


# A duplicate whose original is in a part saved before the interruption is still caught after resuming.
def test_el_duplicado_entre_partes_se_detecta_tras_retomar() -> None:
    registros, propuesta = _preparar()
    almacen = AlmacenQueFallaUnaVez(PARTE_QUE_FALLA)
    importacion = uuid4()
    with pytest.raises(RuntimeError):
        procesar_importacion(importacion, registros, propuesta, CERTEZA, almacen, filas_por_parte=FILAS_POR_PARTE)
    procesar_importacion(importacion, registros, propuesta, CERTEZA, almacen, filas_por_parte=FILAS_POR_PARTE)
    ultima = almacen.filas_de(importacion)[POSICION_DUPLICADA]
    assert ultima.estado == ESTADO_EXCLUIDA and ultima.motivos == ["Duplicada de la fila 1."]


# Stored progress for a different row count is refused, so two files never mix.
def test_no_retoma_con_otro_archivo() -> None:
    registros, propuesta = _preparar()
    almacen = AlmacenEnMemoria()
    importacion = uuid4()
    procesar_importacion(importacion, registros, propuesta, CERTEZA, almacen, filas_por_parte=FILAS_POR_PARTE)
    with pytest.raises(ValueError):
        procesar_importacion(importacion, registros[:-1], propuesta, CERTEZA, almacen, filas_por_parte=FILAS_POR_PARTE)


# Saving the same part twice leaves the store as it was.
def test_guardar_la_misma_parte_dos_veces_no_cambia_nada() -> None:
    almacen = AlmacenEnMemoria()
    avance = AvanceDeImportacion(UUID(int=1), 10, 5).con_parte(0)
    almacen.guardar_parte(avance, 0, [])
    almacen.guardar_parte(avance.con_parte(1), 0, [])
    assert almacen.avance(avance.importacion_id) == avance


# --- PROGRESS STATE -------------------------------------------------------

# Stored progress holds only numbers and states: no document, name or phone, and it round-trips.
def test_el_avance_no_guarda_datos_personales_y_se_reconstruye() -> None:
    registros, propuesta = _preparar()
    almacen = AlmacenEnMemoria()
    avance = procesar_importacion(uuid4(), registros, propuesta, CERTEZA, almacen, filas_por_parte=FILAS_POR_PARTE)
    texto = json.dumps(avance.a_dict())
    assert registros[0][0] not in texto and registros[0][1] not in texto and registros[0][2] not in texto
    assert AvanceDeImportacion.desde_dict(json.loads(texto)) == avance
    assert avance.filas_procesadas == TOTAL_FILAS


# A part size of zero, negative or not an integer is rejected.
@pytest.mark.parametrize("tamano", [0, -5, True, 2.5])
def test_tamano_de_parte_invalido(tamano: object) -> None:
    with pytest.raises(ValueError):
        procesar_importacion(uuid4(), [["x"]], None, CERTEZA, AlmacenEnMemoria(), filas_por_parte=tamano)  # type: ignore[arg-type]
