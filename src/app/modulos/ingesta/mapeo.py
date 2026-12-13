"""Mapeo de columnas del archivo a campos de TRAZA, por reglas; lo dudoso queda sin mapear."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, replace

from ...nucleo.catalogos import TIPOS_DE_APOYO, normalizar_tipo_apoyo
from .formas import clave_de_comparacion

# --- CONSTANTS ------------------------------------------------------------

# Support types come from the single catalog of TRAZA (nucleo/catalogos.py), with its synonyms.
CIUDADES = ("Cali", "Pereira", "Manizales")
UMBRAL_DE_MAPEO = 0.60
CERTEZA_ENCABEZADO_EXACTO = 0.90
CERTEZA_ENCABEZADO_PARCIAL = 0.70
CERTEZA_ENCABEZADO_PARECIDO = 0.65
UMBRAL_DE_PARECIDO = 0.85
FACTOR_FORMA_CONTRADICTORIA = 0.50
PROPORCION_MINIMA_DE_FORMA = 0.70
CERTEZA_CONFIRMADA_POR_PERSONA = 1.0
ORIGEN_REGLAS = "reglas"
ORIGEN_PERSONA = "persona"
ESTADO_EXACTO = "exacto"
ESTADO_DUDOSO = "dudoso"
ESTADO_SIN_CLASIFICAR = "sin_clasificar"
MUESTRA_DE_FILAS = 20
LONGITUD_MINIMA_SINONIMO_PARCIAL = 3
MAX_CANDIDATOS_CATALOGO = 1
INDICE_PRIMER_CANDIDATO = 0
MARGEN_UMBRAL_CATALOGO = 0.1
_PATRON_FECHA = re.compile(r"\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}")
_PATRON_TELEFONO = re.compile(r"\+?\(?\d[\d\s\-().]{6,}")  # also "(310) 555 0101"
_PATRON_CORREO = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
# An identity number: letters, digits and separators, with at least one digit (CC, CE, NIT with dash, passports).
_PATRON_DOCUMENTO = re.compile(r"(?=.*\d)[A-Za-z0-9.\-\s]{3,20}")
_PATRON_MONTO = re.compile(r"[$\s]*\d[\d.,\s]*")


# --- MODELS ---------------------------------------------------------------

# A TRAZA destination field with common source header names.
@dataclass(frozen=True)
class CampoDestino:
    nombre: str
    etiqueta: str
    sinonimos: tuple[str, ...]
    obligatorio: bool = False
    columna_registro: str | None = None
    forma: re.Pattern[str] | None = None


CAMPOS_DESTINO: tuple[CampoDestino, ...] = (
    CampoDestino("tipo_documento", "Tipo de documento", ("tipo documento", "tipo de documento", "tipo doc", "tipo de identificacion", "tipo id")),
    CampoDestino("documento", "Documento de identidad", ("documento", "cedula", "identificacion", "nit", "cc"), forma=_PATRON_DOCUMENTO),
    CampoDestino("nombre_beneficiario", "Nombre del beneficiario", ("nombre completo", "nombre", "beneficiario", "representante")),
    CampoDestino("nombre_negocio", "Nombre del negocio", ("nombre del local", "negocio", "local", "establecimiento", "razon social")),
    CampoDestino("telefono", "Teléfono", ("telefono", "celular", "movil", "whatsapp", "tel"), forma=_PATRON_TELEFONO),
    CampoDestino("correo", "Correo electrónico", ("correo", "email", "e-mail", "correo electronico"), forma=_PATRON_CORREO),
    CampoDestino("ciudad", "Ciudad", ("ciudad", "municipio"), obligatorio=True, columna_registro="ciudad"),
    CampoDestino("direccion", "Dirección", ("direccion", "dir", "ubicacion"), columna_registro="direccion"),
    CampoDestino("tipo_apoyo", "Tipo de apoyo", ("tipo de apoyo", "tipo de ayuda", "apoyo", "ayuda"), obligatorio=True, columna_registro="tipo_apoyo"),
    CampoDestino("descripcion", "Descripción", ("descripcion", "detalle"), columna_registro="descripcion"),
    CampoDestino("monto_cop", "Monto en pesos", ("monto", "valor", "monto cop"), columna_registro="monto_cop", forma=_PATRON_MONTO),
    CampoDestino("fecha", "Fecha de entrega", ("fecha", "fecha entrega", "fecha de entrega"), columna_registro="fecha", forma=_PATRON_FECHA),
    CampoDestino("estado_entrega", "Estado de la entrega", ("estado", "estado entrega", "estado de la entrega"), columna_registro="estado_entrega"),
)
CAMPOS_POR_NOMBRE = {campo.nombre: campo for campo in CAMPOS_DESTINO}


# The destination field, confidence, and decision source for a file column.
@dataclass(frozen=True)
class AsignacionDeColumna:
    columna: int
    encabezado: str
    campo: str | None
    certeza: float
    origen: str = ORIGEN_REGLAS


# Proposed file mapping; columns without enough confidence remain unmapped.
@dataclass(frozen=True)
class PropuestaDeMapeo:
    asignaciones: tuple[AsignacionDeColumna, ...]

    # Columns without a destination field that need a person to assign one.
    @property
    def columnas_sin_mapear(self) -> list[AsignacionDeColumna]:
        return [asignacion for asignacion in self.asignaciones if asignacion.campo is None]

    # Destination fields claimed by multiple columns that need resolution.
    @property
    def conflictos(self) -> dict[str, list[int]]:
        columnas_por_campo: dict[str, list[int]] = {}
        for asignacion in self.asignaciones:
            if asignacion.campo:
                columnas_por_campo.setdefault(asignacion.campo, []).append(asignacion.columna)
        return {campo: columnas for campo, columnas in columnas_por_campo.items() if len(columnas) > 1}

    # Destination field for each column, used by normalization and masking.
    @property
    def campo_por_columna(self) -> dict[int, str | None]:
        return {asignacion.columna: asignacion.campo for asignacion in self.asignaciones}

    # Applies a person’s edits, replacing proposals with confirmed assignments.
    def con_ediciones(self, ediciones: dict[int, str | None]) -> PropuestaDeMapeo:
        # 1. Reject edits that point to a column or a field that does not exist.
        columnas = {asignacion.columna for asignacion in self.asignaciones}
        for columna, campo in ediciones.items():
            if columna not in columnas:
                raise ValueError(f"La columna {columna} no existe en el archivo.")
            if campo is not None and campo not in CAMPOS_POR_NOMBRE:
                raise ValueError(f"El campo «{campo}» no existe en TRAZA.")
        # 2. The person's choice always wins over the proposal.
        nuevas = tuple(
            replace(asignacion, campo=ediciones[asignacion.columna], certeza=CERTEZA_CONFIRMADA_POR_PERSONA, origen=ORIGEN_PERSONA)
            if asignacion.columna in ediciones
            else asignacion
            for asignacion in self.asignaciones
        )
        return PropuestaDeMapeo(nuevas)


# Result of comparing a value with the TRAZA catalog.
@dataclass(frozen=True)
class Emparejamiento:
    valor: str | None
    estado: str  # 1. Allowed states are exact, uncertain, or unclassified.
    candidato: str | None = None



# --- HELPERS --------------------------------------------------------------

# Scores how closely a header matches a field name.
def _certeza_de_encabezado(encabezado: str, campo: CampoDestino) -> float:
    clave = clave_de_comparacion(encabezado)
    mejor = 0.0
    for sinonimo in campo.sinonimos:
        clave_sinonimo = clave_de_comparacion(sinonimo)
        if clave == clave_sinonimo:
            return CERTEZA_ENCABEZADO_EXACTO
        if len(clave_sinonimo) >= LONGITUD_MINIMA_SINONIMO_PARCIAL and clave_sinonimo in clave:
            mejor = max(mejor, CERTEZA_ENCABEZADO_PARCIAL)
        elif difflib.SequenceMatcher(None, clave, clave_sinonimo).ratio() >= UMBRAL_DE_PARECIDO:
            mejor = max(mejor, CERTEZA_ENCABEZADO_PARECIDO)
    return mejor


# Checks whether sample values match the expected field shape.
def _valores_con_la_forma(valores: list[str], campo: CampoDestino) -> bool:
    if campo.forma is None:
        return True
    con_texto = [valor.strip() for valor in valores if valor.strip()]
    if not con_texto:
        return True
    coinciden = sum(1 for valor in con_texto if campo.forma.fullmatch(valor))
    return coinciden / len(con_texto) >= PROPORCION_MINIMA_DE_FORMA


# Chooses the best field or leaves the column unmapped below the confidence threshold.
def _asignar_columna(columna: int, encabezado: str, valores: list[str]) -> AsignacionDeColumna:
    mejor_campo: str | None = None
    mejor_certeza = 0.0
    for campo in CAMPOS_DESTINO:
        certeza = _certeza_de_encabezado(encabezado, campo)
        # 1. A header that fits but values that do not (a "Phone" column full of names) halves the certainty.
        if certeza and not _valores_con_la_forma(valores, campo):
            certeza *= FACTOR_FORMA_CONTRADICTORIA
        if certeza > mejor_certeza:
            mejor_campo, mejor_certeza = campo.nombre, certeza
    # 2. Below the threshold we leave the column unmapped instead of guessing.
    if mejor_certeza < UMBRAL_DE_MAPEO:
        return AsignacionDeColumna(columna, encabezado, None, mejor_certeza)
    return AsignacionDeColumna(columna, encabezado, mejor_campo, mejor_certeza)


# --- MAIN -----------------------------------------------------------------

# Maps columns with header and shape rules only, without network or model calls.
def proponer_mapeo(encabezados: list[str], filas: list[list[str]]) -> PropuestaDeMapeo:
    asignaciones = []
    for columna, encabezado in enumerate(encabezados):
        # 1. Sample the first values of the column to confirm the header against its shape.
        valores = [fila[columna] for fila in filas[:MUESTRA_DE_FILAS] if columna < len(fila)]
        asignaciones.append(_asignar_columna(columna, encabezado, valores))
    return PropuestaDeMapeo(tuple(asignaciones))


# Matches a support type with the single catalog: canonical value or synonym; a close spelling is only a suggestion.
def emparejar_tipo_de_apoyo(valor: str) -> Emparejamiento:
    canonico = normalizar_tipo_apoyo(valor)
    if canonico is not None:
        return Emparejamiento(canonico, ESTADO_EXACTO)
    return emparejar_con_catalogo(valor, TIPOS_DE_APOYO)


# Matches a file value against the TRAZA catalog locally; file values never leave the server.
def emparejar_con_catalogo(valor: str, catalogo: tuple[str, ...]) -> Emparejamiento:
    clave = clave_de_comparacion(valor)
    if not clave:
        return Emparejamiento(None, ESTADO_SIN_CLASIFICAR)
    # 1. Exact match ignoring case, accents and spaces.
    por_clave = {clave_de_comparacion(opcion): opcion for opcion in catalogo}
    if clave in por_clave:
        return Emparejamiento(por_clave[clave], ESTADO_EXACTO)
    # 2. A close spelling is only a suggestion; a person must confirm it.
    parecido = difflib.get_close_matches(
        clave,
        list(por_clave),
        n=MAX_CANDIDATOS_CATALOGO,
        cutoff=UMBRAL_DE_PARECIDO - MARGEN_UMBRAL_CATALOGO,
    )
    if parecido:
        return Emparejamiento(None, ESTADO_DUDOSO, por_clave[parecido[INDICE_PRIMER_CANDIDATO]])
    # 3. Nothing close: leave it unclassified, never invent a value.
    return Emparejamiento(None, ESTADO_SIN_CLASIFICAR)
