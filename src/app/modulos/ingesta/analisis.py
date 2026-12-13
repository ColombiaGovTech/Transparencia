"""Análisis de un archivo de entidad: lee, mapea, normaliza y valida; no guarda nada."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .formas import parece_encabezado
from .lector_csv import leer_csv
from .lector_xlsx import leer_xlsx
from .limites import MENSAJE_SIN_FILAS, ArchivoInvalido, validar_archivo
from .mapeo import PropuestaDeMapeo
from .modelo import ESTADO_PAUSADO_POR_COSTO, ESTADO_SOLO_REGLAS, ControlDeCosto, ModeloDeExtraccion, proponer_mapeo_asistido
from .normalizacion import normalizar_fila
from .validacion import InformeDeCalidad, validar_certeza, validar_filas

# --- CONSTANTS ------------------------------------------------------------

ESTADO_LISTO = "listo"
ESTADO_REQUIERE_HOJA = "requiere_hoja"
ESTADO_REQUIERE_ENCABEZADO = "requiere_confirmacion_de_encabezado"
ESTADO_REQUIERE_RESOLVER_MAPEO = "requiere_resolver_mapeo"
ESTADO_PAUSADA_POR_COSTO = "pausada_por_costo"
PREFIJO_COLUMNA_SIN_NOMBRE = "columna_"
PRIMER_NUMERO_DE_COLUMNA = 1
PRIMER_INDICE_DE_FILA = 0
INDICE_PRIMER_DATO = 1
DESPLAZAMIENTO_CON_ENCABEZADO = 1
DESPLAZAMIENTO_SIN_ENCABEZADO = 0
INDICE_BASE_DE_FILA = 1
INDICE_BASE_DE_FILA_ARCHIVO = 0


# --- MODELS ---------------------------------------------------------------

# Analysis result with pending decisions, proposed mapping, and validation report.
@dataclass(frozen=True)
class ResultadoDeAnalisis:
    estado: str
    hojas: list[str] = field(default_factory=list)
    hoja: str | None = None
    encabezados: list[str] = field(default_factory=list)
    propuesta: PropuestaDeMapeo | None = None
    informe: InformeDeCalidad | None = None
    origen_del_mapeo: str = ESTADO_SOLO_REGLAS
    aviso: str | None = None
    control: ControlDeCosto | None = None


# A file read, with its header decided and its mapping proposed, ready to be processed by parts.
@dataclass(frozen=True)
class Preparacion:
    resultado: ResultadoDeAnalisis
    registros: list[list[str]] = field(default_factory=list)
    filas_con_formula: frozenset[int] = frozenset()

    # True when the mapping is settled and the rows can be normalized and validated.
    @property
    def lista_para_procesar(self) -> bool:
        return self.resultado.estado == ESTADO_LISTO


# --- HELPERS --------------------------------------------------------------

# Names columns columna_1..n when the file has no header row.
def _encabezados_genericos(cantidad: int) -> list[str]:
    return [f"{PREFIJO_COLUMNA_SIN_NOMBRE}{numero}" for numero in range(PRIMER_NUMERO_DE_COLUMNA, cantidad + PRIMER_NUMERO_DE_COLUMNA)]


# --- MAIN -----------------------------------------------------------------

# Reads the file, settles the header and proposes the mapping, without normalizing or storing rows.
def preparar_importacion(
    nombre_archivo: str,
    contenido: bytes,
    *,
    certeza_fuente: float,
    hoja: str | None = None,
    primera_fila_es_encabezado: bool | None = None,
    ediciones_de_mapeo: dict[int, str | None] | None = None,
    modelo: ModeloDeExtraccion | None = None,
    control_de_costo: ControlDeCosto | None = None,
) -> Preparacion:
    # 1. Fail fast on a bad certainty, then check name and size, then read with the reader of that format.
    validar_certeza(certeza_fuente)
    extension = validar_archivo(nombre_archivo, contenido)
    tabla = leer_csv(contenido) if extension == ".csv" else leer_xlsx(contenido, hoja)
    # 2. Several sheets and none chosen: the person picks, we never guess.
    if tabla.requiere_elegir_hoja:
        return Preparacion(ResultadoDeAnalisis(ESTADO_REQUIERE_HOJA, hojas=tabla.hojas))
    if not tabla.filas:
        raise ArchivoInvalido(MENSAJE_SIN_FILAS)
    # 3. Decide whether the first row is a header; if it looks like data, ask instead of guessing.
    columnas = max(len(fila) for fila in tabla.filas)
    es_encabezado = parece_encabezado(tabla.filas[PRIMER_INDICE_DE_FILA]) if primera_fila_es_encabezado is None else primera_fila_es_encabezado
    if primera_fila_es_encabezado is None and not es_encabezado:
        return Preparacion(
            ResultadoDeAnalisis(ESTADO_REQUIERE_ENCABEZADO, tabla.hojas, tabla.hoja, _encabezados_genericos(columnas))
        )
    encabezados = tabla.filas[PRIMER_INDICE_DE_FILA] if es_encabezado else _encabezados_genericos(columnas)
    registros = tabla.filas[INDICE_PRIMER_DATO:] if es_encabezado else tabla.filas
    desplazamiento = DESPLAZAMIENTO_CON_ENCABEZADO if es_encabezado else DESPLAZAMIENTO_SIN_ENCABEZADO
    if not registros:
        raise ArchivoInvalido(MENSAJE_SIN_FILAS)
    # 4. Rules propose the mapping; the model, if on and within budget, only fills gaps; the person's edits win.
    asistido = proponer_mapeo_asistido(encabezados, registros, modelo, control_de_costo)
    propuesta = asistido.propuesta.con_ediciones(ediciones_de_mapeo) if ediciones_de_mapeo else asistido.propuesta
    comun = {"origen_del_mapeo": asistido.estado, "aviso": asistido.aviso, "control": asistido.control}
    con_formula = frozenset(
        indice - desplazamiento for indice in tabla.filas_con_formula_sin_valor if indice - desplazamiento >= INDICE_BASE_DE_FILA_ARCHIVO
    )
    # 5. Out of AI budget: stop at a resumable point, keeping the rules proposal (CA-14).
    if asistido.estado == ESTADO_PAUSADO_POR_COSTO:
        estado = ESTADO_PAUSADA_POR_COSTO
    # 6. Two columns on one field must be resolved before any row is normalized.
    elif propuesta.conflictos:
        estado = ESTADO_REQUIERE_RESOLVER_MAPEO
    else:
        estado = ESTADO_LISTO
    resultado = ResultadoDeAnalisis(estado, tabla.hojas, tabla.hoja, encabezados, propuesta, **comun)
    return Preparacion(resultado, registros, con_formula)


# Analyzes a CSV or XLSX and returns its mapping and quality report without storing data.
def analizar_archivo(
    nombre_archivo: str,
    contenido: bytes,
    *,
    certeza_fuente: float,
    hoja: str | None = None,
    primera_fila_es_encabezado: bool | None = None,
    ediciones_de_mapeo: dict[int, str | None] | None = None,
    modelo: ModeloDeExtraccion | None = None,
    control_de_costo: ControlDeCosto | None = None,
) -> ResultadoDeAnalisis:
    preparacion = preparar_importacion(
        nombre_archivo,
        contenido,
        certeza_fuente=certeza_fuente,
        hoja=hoja,
        primera_fila_es_encabezado=primera_fila_es_encabezado,
        ediciones_de_mapeo=ediciones_de_mapeo,
        modelo=modelo,
        control_de_costo=control_de_costo,
    )
    resultado = preparacion.resultado
    if not preparacion.lista_para_procesar or resultado.propuesta is None:
        return resultado
    # 1. Normalize and validate every row; the worker does the same part by part for large files.
    normalizadas = [
        normalizar_fila(posicion + INDICE_BASE_DE_FILA, fila, resultado.propuesta) for posicion, fila in enumerate(preparacion.registros)
    ]
    informe = validar_filas(normalizadas, certeza_fuente, preparacion.filas_con_formula)
    return replace(resultado, informe=informe)
