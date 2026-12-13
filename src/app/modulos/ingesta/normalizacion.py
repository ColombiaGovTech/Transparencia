"""Normalización de celdas (fecha, teléfono, ciudad, tipo, nombre) y máscara de datos personales."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from ...nucleo.seudonimo import ContactoInvalido, normalizar_telefono
from .mapeo import (
    CIUDADES,
    ESTADO_DUDOSO,
    ESTADO_EXACTO,
    TIPOS_DE_APOYO,
    PropuestaDeMapeo,
    emparejar_con_catalogo,
)

# --- CONSTANTS ------------------------------------------------------------

MARCADOR_DATO_PROTEGIDO = "«dato protegido»"
CAMPOS_PROTEGIDOS = frozenset({"documento", "telefono", "correo"})
CAMPOS_SIN_MASCARA_POR_FORMA = frozenset({"monto_cop", "fecha"})
PARTICULAS_DE_NOMBRE = frozenset({"de", "del", "la", "las", "los", "y", "e"})
_PATRON_FECHA_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_PATRON_FECHA_LATINA = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})")
_PATRON_CORREO = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PATRON_MONTO = re.compile(r"[^\d]")
LARGO_MINIMO_DOCUMENTO = 8
LARGO_MAXIMO_DOCUMENTO = 11


# --- MODELS ---------------------------------------------------------------

# Una fila ya normalizada: valores limpios, su original enmascarado y los problemas que encontró.
@dataclass
class FilaNormalizada:
    indice: int
    valores: dict[str, object] = field(default_factory=dict)
    original_enmascarado: list[str] = field(default_factory=list)
    problemas: list[str] = field(default_factory=list)


# --- HELPERS --------------------------------------------------------------

# Dice si un texto parece un documento o un teléfono (8 a 11 dígitos o con +57).
def _parece_documento_o_telefono(texto: str) -> bool:
    valor = texto.strip()
    if valor.startswith("+57"):
        return True
    digitos = re.sub(r"[\s.\-]", "", valor)
    return digitos.isdigit() and LARGO_MINIMO_DOCUMENTO <= len(digitos) <= LARGO_MAXIMO_DOCUMENTO


# Cruza ciudad o tipo de apoyo con el catálogo de TRAZA y anota lo dudoso o sin clasificar.
def _normalizar_con_catalogo(resultado: FilaNormalizada, campo: str, celda: str) -> None:
    catalogo = CIUDADES if campo == "ciudad" else TIPOS_DE_APOYO
    etiqueta = "ciudad" if campo == "ciudad" else "tipo de apoyo"
    emparejamiento = emparejar_con_catalogo(celda, catalogo)
    if emparejamiento.estado == ESTADO_EXACTO:
        resultado.valores[campo] = emparejamiento.valor
    elif emparejamiento.estado == ESTADO_DUDOSO:
        resultado.problemas.append(f"El {etiqueta} «{celda}» es dudoso; ¿es «{emparejamiento.candidato}»?")
    else:
        resultado.problemas.append(f"El {etiqueta} «{celda}» no se pudo clasificar.")


# --- MAIN -----------------------------------------------------------------

# Lee una fecha DD/MM/AAAA o ISO; devuelve None si no es una fecha real (31/02/2026, texto).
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


# Deja el teléfono solo con dígitos (sin indicativo 57) o None si no es válido.
def normalizar_telefono_de_celda(texto: str) -> str | None:
    try:
        return normalizar_telefono(texto)
    except ContactoInvalido:
        return None


# Limpia espacios y mayúsculas de un nombre, dejando las partículas (de, del, la) en minúscula.
def normalizar_nombre(texto: str) -> str:
    palabras = str(texto or "").split()
    resultado = []
    for posicion, palabra in enumerate(palabras):
        minuscula = palabra.lower()
        resultado.append(minuscula if posicion and minuscula in PARTICULAS_DE_NOMBRE else minuscula.capitalize())
    return " ".join(resultado)


# Deja el monto como entero en pesos, o None si no tiene dígitos.
def normalizar_monto(texto: str) -> int | None:
    digitos = _PATRON_MONTO.sub("", str(texto or "").split(",")[0].replace(".", ""))
    return int(digitos) if digitos else None


# Cambia por el marcador toda celda de documento, teléfono o correo, también en columnas sin mapear.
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


# Normaliza una fila completa según el mapeo; deja vacío lo que falta y anota cada problema.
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
                resultado.problemas.append(f"La fecha «{celda}» no es válida.")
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
        elif campo in ("nombre_beneficiario", "nombre_negocio"):
            resultado.valores[campo] = normalizar_nombre(celda)
        else:
            resultado.valores[campo] = celda
    return resultado
