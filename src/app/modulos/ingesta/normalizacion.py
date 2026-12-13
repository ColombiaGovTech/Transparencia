"""Normalización de celdas (fecha, teléfono, ciudad, tipo, nombre) y máscara de datos personales."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from ...nucleo.seudonimo import (
    ContactoInvalido,
    DocumentoInvalido,
    normalizar_correo,
    normalizar_numero,
    normalizar_telefono,
    normalizar_tipo,
)
from .mapeo import (
    CIUDADES,
    ESTADO_DUDOSO,
    ESTADO_EXACTO,
    PropuestaDeMapeo,
    emparejar_con_catalogo,
    emparejar_tipo_de_apoyo,
)

# --- CONSTANTS ------------------------------------------------------------

MARCADOR_DATO_PROTEGIDO = "«dato protegido»"
CAMPOS_PROTEGIDOS = frozenset({"documento", "telefono", "correo"})
CAMPOS_SIN_MASCARA_POR_FORMA = frozenset({"monto_cop", "fecha"})
PARTICULAS_DE_NOMBRE = frozenset({"de", "del", "la", "las", "los", "y", "e"})
_PATRON_FECHA_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_PATRON_FECHA_LATINA = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")
_PATRON_CORREO = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PATRON_MONEDA = re.compile(r"(?i)cop|\$|\s")
_PATRON_MONTO_VALIDO = re.compile(r"[\d.,]+")
_PATRON_ENTERO_CON_MILES = re.compile(r"\d{1,3}(\.\d{3})+|\d+")
LARGO_MINIMO_DOCUMENTO = 8
LARGO_MAXIMO_DOCUMENTO = 11
SEPARADOR_DECIMAL_CSV = ","


# --- MODELS ---------------------------------------------------------------

# A normalized row with cleaned values, a masked original, and detected issues.
@dataclass
class FilaNormalizada:
    indice: int
    valores: dict[str, object] = field(default_factory=dict)
    original_enmascarado: list[str] = field(default_factory=list)
    problemas: list[str] = field(default_factory=list)


# --- HELPERS --------------------------------------------------------------

# Checks whether text resembles an identity number or phone number.
def _parece_documento_o_telefono(texto: str) -> bool:
    valor = texto.strip()
    if valor.startswith("+57"):
        return True
    digitos = re.sub(r"[\s.\-]", "", valor)
    return digitos.isdigit() and LARGO_MINIMO_DOCUMENTO <= len(digitos) <= LARGO_MAXIMO_DOCUMENTO


# Matches a city or support type against the TRAZA catalog and flags uncertain values.
# The reasons never repeat the cell: a misplaced column would copy a name or an address into them.
def _normalizar_con_catalogo(resultado: FilaNormalizada, campo: str, celda: str) -> None:
    etiqueta = "ciudad" if campo == "ciudad" else "tipo de apoyo"
    emparejamiento = emparejar_con_catalogo(celda, CIUDADES) if campo == "ciudad" else emparejar_tipo_de_apoyo(celda)
    if emparejamiento.estado == ESTADO_EXACTO:
        resultado.valores[campo] = emparejamiento.valor
    elif emparejamiento.estado == ESTADO_DUDOSO:
        # The candidate comes from the catalog, never from the file.
        resultado.problemas.append(f'El {etiqueta} es dudoso; ¿es "{emparejamiento.candidato}"?')
    else:
        resultado.problemas.append(f"El {etiqueta} no se pudo clasificar.")


# --- MAIN -----------------------------------------------------------------

# Parses a day-first or ISO date and returns None for invalid dates or text.
def normalizar_fecha(texto: str) -> date | None:
    valor = str(texto or "").strip()
    # 1. ISO first, because 2026-04-03 must never be read as day-month.
    iso = _PATRON_FECHA_ISO.fullmatch(valor)
    latina = _PATRON_FECHA_LATINA.fullmatch(valor)
    if iso:
        anio, mes, dia = (int(grupo) for grupo in iso.groups())
    elif latina:
        # 2. Colombian files write day first, so 03/04/2026 is April 3rd.
        dia, mes, anio = (int(grupo) for grupo in latina.groups())
    else:
        return None
    # 3. date() rejects impossible days like February 31st.
    try:
        return date(anio, mes, dia)
    except ValueError:
        return None


# Normalizes a phone number to digits without country code or returns None.
def normalizar_telefono_de_celda(texto: str) -> str | None:
    try:
        return normalizar_telefono(texto)
    except ContactoInvalido:
        return None


# Normalizes name spacing and capitalization while lowercasing common particles.
def normalizar_nombre(texto: str) -> str:
    palabras = str(texto or "").split()
    resultado = []
    for posicion, palabra in enumerate(palabras):
        minuscula = palabra.lower()
        resultado.append(minuscula if posicion and minuscula in PARTICULAS_DE_NOMBRE else minuscula.capitalize())
    return " ".join(resultado)


# Converts a monetary amount to whole pesos, or returns None when it is ambiguous (never rounds or cuts).
def normalizar_monto(texto: str) -> int | None:
    # 1. Drop the currency marks and spaces; anything else that is not a digit, dot or comma is not an amount.
    limpio = _PATRON_MONEDA.sub("", str(texto or ""))
    if not _PATRON_MONTO_VALIDO.fullmatch(limpio):
        return None
    entero, coma, decimales = limpio.partition(SEPARADOR_DECIMAL_CSV)
    # 2. Cents are never rounded or dropped in silence: the row goes to review.
    if coma and decimales.strip("0"):
        return None
    # 3. Dots must be thousands separators (1.500.000); "1.5.0" or "150.50" is ambiguous, so it is not guessed.
    if not _PATRON_ENTERO_CON_MILES.fullmatch(entero):
        return None
    return int(entero.replace(".", ""))


# Normalizes an identity number (no dots, spaces or dashes), or returns None if it is not a document.
def normalizar_documento(texto: str) -> str | None:
    try:
        numero = normalizar_numero(texto)
    except DocumentoInvalido:
        return None
    # 1. At least one digit: a word such as "N/A" or "ABC" is not an identity number.
    return numero if any(caracter.isdigit() for caracter in numero) else None


# Normalizes an email address to lowercase, or returns None when it has no valid form.
def normalizar_correo_de_celda(texto: str) -> str | None:
    try:
        return normalizar_correo(texto)
    except ContactoInvalido:
        return None


# Normalizes a document type (CC, CE, NIT...), or returns None when it does not look like one.
def normalizar_tipo_de_documento(texto: str) -> str | None:
    try:
        return normalizar_tipo(texto)
    except DocumentoInvalido:
        return None


# Masks identity, phone, and email cells, including unmapped columns.
def enmascarar_fila(fila: list[str], mapeo: PropuestaDeMapeo) -> list[str]:
    campos = mapeo.campo_por_columna
    enmascarada = []
    for columna, celda in enumerate(fila):
        campo = campos.get(columna)
        # 1. Columns mapped to a protected field are always masked.
        if campo in CAMPOS_PROTEGIDOS:
            enmascarada.append(MARCADOR_DATO_PROTEGIDO if celda.strip() else celda)
            continue
        # 2. Money and dates are plain data and can be long numbers, so we keep them.
        if campo in CAMPOS_SIN_MASCARA_POR_FORMA:
            enmascarada.append(celda)
            continue
        # 3. Any other cell that looks like an ID, phone or email is masked, even if nobody mapped it.
        sospechosa = _parece_documento_o_telefono(celda) or bool(_PATRON_CORREO.fullmatch(celda.strip()))
        enmascarada.append(MARCADOR_DATO_PROTEGIDO if sospechosa else celda)
    return enmascarada


# Normalizes a row using its mapping, leaving missing values empty and recording issues.
def normalizar_fila(indice: int, fila: list[str], mapeo: PropuestaDeMapeo) -> FilaNormalizada:
    resultado = FilaNormalizada(indice=indice, original_enmascarado=enmascarar_fila(fila, mapeo))
    for columna, campo in mapeo.campo_por_columna.items():
        celda = fila[columna].strip() if columna < len(fila) else ""
        if campo is None or not celda:
            continue
        # 1. Each field has its own cleaning rule; protected fields keep only a checked, normalized form.
        if campo == "fecha":
            fecha = normalizar_fecha(celda)
            if fecha is None:
                resultado.problemas.append("La fecha no es válida.")
            else:
                resultado.valores[campo] = fecha.isoformat()
        elif campo == "telefono":
            telefono = normalizar_telefono_de_celda(celda)
            if telefono is None:
                resultado.problemas.append("El teléfono no es válido.")
            else:
                resultado.valores[campo] = telefono
        elif campo in ("ciudad", "tipo_apoyo"):
            _normalizar_con_catalogo(resultado, campo, celda)
        elif campo == "monto_cop":
            monto = normalizar_monto(celda)
            if monto is None:
                resultado.problemas.append("El monto no es válido.")
            else:
                resultado.valores[campo] = monto
        elif campo == "documento":
            documento = normalizar_documento(celda)
            if documento is None:
                resultado.problemas.append("El documento no es válido.")
            else:
                resultado.valores[campo] = documento
        elif campo == "correo":
            correo = normalizar_correo_de_celda(celda)
            if correo is None:
                resultado.problemas.append("El correo no es válido.")
            else:
                resultado.valores[campo] = correo
        elif campo == "tipo_documento":
            tipo = normalizar_tipo_de_documento(celda)
            if tipo is None:
                resultado.problemas.append("El tipo de documento no es válido.")
            else:
                resultado.valores[campo] = tipo
        elif campo in ("nombre_beneficiario", "nombre_negocio"):
            resultado.valores[campo] = normalizar_nombre(celda)
        else:
            resultado.valores[campo] = celda
    return resultado
