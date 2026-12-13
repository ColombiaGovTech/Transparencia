"""Proceso por partes de una importación: avance, reanudación y una sola pasada por fila.

Una parte es la unidad que se guarda y se retoma. El almacén guarda las filas de una parte y el
avance en un solo paso, e ignora una parte ya guardada: así reintentar o retomar no duplica nada
(CA-13). El avance solo lleva números y estados, nunca datos de personas. La implementación con
tablas la trae la persistencia del issue (PR-C); aquí vive la de memoria, que usan la petición
corta y las pruebas.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Protocol
from uuid import UUID

from .limites import FILAS_POR_PARTE, MAX_FILAS_EN_PETICION
from .mapeo import PropuestaDeMapeo
from .normalizacion import normalizar_fila
from .validacion import FilaValidada, validar_filas

# --- CONSTANTS ------------------------------------------------------------

MODO_EN_PETICION = "en_peticion"
MODO_TRABAJADOR = "trabajador"
ESTADO_EN_CURSO = "en_curso"
ESTADO_TERMINADA = "terminada"
INDICE_BASE_DE_FILA = 1
PRIMERA_PARTE = 0
MINIMO_FILAS_POR_PARTE = 1

MENSAJE_ARCHIVO_DISTINTO = "El avance guardado no corresponde a este archivo; no se retoma para no mezclar filas."
MENSAJE_PARTE_INVALIDA = "El tamaño de parte debe ser un entero mayor que cero."


# --- MODELS ---------------------------------------------------------------

# Progress of one import: how many rows, how they are split, and which parts are done.
@dataclass(frozen=True)
class AvanceDeImportacion:
    importacion_id: UUID
    total_filas: int
    filas_por_parte: int
    partes_completas: frozenset[int] = field(default_factory=frozenset)

    # Number of parts the file is split into.
    @property
    def numero_de_partes(self) -> int:
        return -(-self.total_filas // self.filas_por_parte)

    # Done when every part is saved; otherwise still running.
    @property
    def estado(self) -> str:
        return ESTADO_TERMINADA if len(self.partes_completas) == self.numero_de_partes else ESTADO_EN_CURSO

    # Rows already processed, for the progress shown to the entity.
    @property
    def filas_procesadas(self) -> int:
        return sum(len(self.rango(parte)) for parte in self.partes_completas)

    # Zero-based row positions covered by a part.
    def rango(self, parte: int) -> range:
        inicio = parte * self.filas_por_parte
        return range(inicio, min(inicio + self.filas_por_parte, self.total_filas))

    # Same progress with one more part done.
    def con_parte(self, parte: int) -> AvanceDeImportacion:
        return replace(self, partes_completas=self.partes_completas | {parte})

    # Plain values only (no rows, no personal data), ready to persist.
    def a_dict(self) -> dict[str, object]:
        return {
            "importacion_id": str(self.importacion_id),
            "total_filas": self.total_filas,
            "filas_por_parte": self.filas_por_parte,
            "partes_completas": sorted(self.partes_completas),
            "estado": self.estado,
        }

    # Rebuilds progress from what `a_dict` stored.
    @classmethod
    def desde_dict(cls, datos: dict[str, object]) -> AvanceDeImportacion:
        partes = datos["partes_completas"]
        assert isinstance(partes, list)
        return cls(
            UUID(str(datos["importacion_id"])),
            int(str(datos["total_filas"])),
            int(str(datos["filas_por_parte"])),
            frozenset(int(parte) for parte in partes),
        )


# Where parts and progress are kept; saving a part and its progress is one atomic step.
class AlmacenDeAvance(Protocol):
    # Stored progress of an import, or None if it never started.
    def avance(self, importacion_id: UUID) -> AvanceDeImportacion | None: ...

    # Saves a part's rows and the new progress together; a part already saved is ignored.
    def guardar_parte(self, avance: AvanceDeImportacion, parte: int, filas: list[FilaValidada]) -> None: ...


# In-memory store for the short in-request path and for tests.
@dataclass
class AlmacenEnMemoria:
    avances: dict[UUID, AvanceDeImportacion] = field(default_factory=dict)
    partes: dict[tuple[UUID, int], list[FilaValidada]] = field(default_factory=dict)

    # Stored progress of an import, or None if it never started.
    def avance(self, importacion_id: UUID) -> AvanceDeImportacion | None:
        return self.avances.get(importacion_id)

    # Saves a part and its progress together; saving the same part twice changes nothing.
    def guardar_parte(self, avance: AvanceDeImportacion, parte: int, filas: list[FilaValidada]) -> None:
        clave = (avance.importacion_id, parte)
        if clave in self.partes:
            return
        self.partes[clave] = list(filas)
        self.avances[avance.importacion_id] = avance

    # All saved rows of an import, in file order.
    def filas_de(self, importacion_id: UUID) -> list[FilaValidada]:
        claves = sorted(parte for (importacion, parte) in self.partes if importacion == importacion_id)
        return [fila for parte in claves for fila in self.partes[(importacion_id, parte)]]


# --- HELPERS --------------------------------------------------------------

# Normalizes and validates the rows of one part, sharing the duplicate index with earlier parts.
def _validar_parte(
    avance: AvanceDeImportacion,
    parte: int,
    registros: list[list[str]],
    propuesta: PropuestaDeMapeo,
    certeza_fuente: float,
    filas_con_formula: frozenset[int],
    vistas: dict[str, int],
) -> list[FilaValidada]:
    posiciones = avance.rango(parte)
    # 1. Row numbers stay global, so "duplicate of row N" points to the real row in the file.
    normalizadas = [normalizar_fila(posicion + INDICE_BASE_DE_FILA, registros[posicion], propuesta) for posicion in posiciones]
    # 2. Formula flags are global positions; shift them to positions inside this part.
    con_formula = frozenset(indice - posiciones.start for indice in filas_con_formula if indice in posiciones)
    return validar_filas(normalizadas, certeza_fuente, con_formula, vistas).filas


# --- MAIN -----------------------------------------------------------------

# Small files run inside the request; larger ones are queued for the worker (CA-12).
def modo_de_proceso(total_filas: int) -> str:
    return MODO_EN_PETICION if total_filas <= MAX_FILAS_EN_PETICION else MODO_TRABAJADOR


# Processes the parts not yet saved, resuming after the last complete one; each row is saved once.
def procesar_importacion(
    importacion_id: UUID,
    registros: list[list[str]],
    propuesta: PropuestaDeMapeo,
    certeza_fuente: float,
    almacen: AlmacenDeAvance,
    *,
    filas_con_formula: frozenset[int] = frozenset(),
    filas_por_parte: int = FILAS_POR_PARTE,
) -> AvanceDeImportacion:
    if isinstance(filas_por_parte, bool) or not isinstance(filas_por_parte, int) or filas_por_parte < MINIMO_FILAS_POR_PARTE:
        raise ValueError(MENSAJE_PARTE_INVALIDA)
    # 1. Resume from stored progress; a different row count means a different file, so stop.
    avance = almacen.avance(importacion_id) or AvanceDeImportacion(importacion_id, len(registros), filas_por_parte)
    if avance.total_filas != len(registros):
        raise ValueError(MENSAJE_ARCHIVO_DISTINTO)
    # 2. The duplicate index is rebuilt from saved parts instead of being stored with personal data.
    vistas: dict[str, int] = {}
    for parte in range(PRIMERA_PARTE, avance.numero_de_partes):
        filas = _validar_parte(avance, parte, registros, propuesta, certeza_fuente, filas_con_formula, vistas)
        if parte in avance.partes_completas:
            continue
        # 3. Rows and progress go together; if the process dies before this line, the part is redone whole.
        avance = avance.con_parte(parte)
        almacen.guardar_parte(avance, parte, filas)
    return avance
