"""Lectura, mapeo y validación de archivos de ayudas (CSV y XLSX). SIMULADO: lo reemplaza el issue #15.

SIN USO: desde el reemplazo del contrato (PR-C del #15) nada lo importa; el contrato usa `analisis`,
`trabajador` y `guardado`. Se deja porque nada se borra: quien cierre el #15 decide si lo retira.

Es la parte mecánica del flujo B: detecta el formato, lee, propone qué columna es cada
campo de TRAZA y valida fila por fila. El mapeo lo propone una tabla de nombres de
columna, sin IA, y una columna dudosa queda sin mapear para que la entidad la asigne
(nunca se adivina). Nada de aquí guarda datos: devuelve valores y los motivos de cada
fila rechazada. Los datos personales no salen de este archivo hacia ningún modelo.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from ...nucleo import seudonimo
from ...nucleo.datos.protocolo import ValorInvalido

CAMPOS = (
    "tipo_documento", "numero_documento", "nombre", "telefono", "negocio", "ciudad", "direccion",
    "tipo_apoyo", "descripcion", "monto_cop", "fecha", "estado_entrega",
)
OBLIGATORIOS = ("ciudad", "tipo_apoyo")  # los demás pueden faltar y quedan vacíos: no se inventa nada
LIMITE_DE_FILAS = 50_000

# Nombre de columna sin tildes ni signos -> campo de TRAZA. Lo que no está aquí queda sin mapear.
_ALIAS_POR_CAMPO: dict[str, tuple[str, ...]] = {
    "tipo_documento": ("tipodoc", "tipodocumento", "tipodedocumento", "tipodeidentificacion", "tipoid"),
    "numero_documento": ("cedula", "documento", "numerodocumento", "nodocumento", "identificacion", "nitcc", "cc",
                         "nit", "doc", "documentodeidentidad", "numerodeidentificacion"),
    "nombre": ("nombrecompleto", "beneficiario", "representante", "nombre", "titular", "nombres", "nombreyapellido"),
    "telefono": ("celular", "telefono", "tel", "movil", "whatsapp", "contacto"),
    "negocio": ("nombredellocal", "negocio", "establecimiento", "local", "razonsocial", "nombredelnegocio"),
    "ciudad": ("ciudad", "municipio"),
    "direccion": ("direccion", "dir", "direcciondelnegocio", "barriodireccion", "domicilio"),
    "tipo_apoyo": ("tipodeayuda", "tipoayuda", "apoyoentregado", "apoyo", "concepto", "tipodeapoyo", "ayuda",
                   "ayudaentregada"),
    "descripcion": ("descripcion", "detalle", "detalledelaayuda"),
    "monto_cop": ("valor", "monto", "montocop", "valortotal", "valorcop", "montoenpesos", "valorentregado"),
    "fecha": ("fecha", "fechaentrega", "fechadeentrega", "fechadelaayuda", "fechadeayuda"),
    "estado_entrega": ("estado", "estadoentrega", "entregado", "entregada", "estadodelaentrega"),
}
ALIAS: dict[str, str] = {a: campo for campo, alias in _ALIAS_POR_CAMPO.items() for a in alias}

_TIPOS_DE_APOYO = {
    "kit de alimentos": ("kit de alimentos", "kit alimentos", "mercado", "alimentos", "kit alimenticio"),
    "bono de arriendo": ("bono de arriendo", "bono arriendo", "arriendo"),
    "kit de recuperación": ("kit de recuperacion", "kit recuperacion", "kit de herramientas"),
}
_APOYO_POR_ALIAS = {a: oficial for oficial, alias in _TIPOS_DE_APOYO.items() for a in alias}

_ENTREGADO = {"entregado", "entregada", "si", "x", "ok", "1"}
_NO_ENTREGADO = {"no", "no entregado", "no entregada"}


@dataclass(slots=True)
class Tabla:
    formato: str  # csv | xlsx
    delimitador: str | None
    encabezados: list[str]
    filas: list[tuple[int, list[Any]]]  # (número de fila en el archivo, celdas)
    en_blanco: int = 0


@dataclass(slots=True)
class Validacion:
    validas: list[dict[str, Any]] = field(default_factory=list)
    errores: list[dict[str, Any]] = field(default_factory=list)


# ---------------------------------------------------------------- lectura

def sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def clave_de_encabezado(texto: str) -> str:
    return re.sub(r"[^a-z0-9]", "", sin_tildes(str(texto or "")).lower())


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    return str(valor).strip()


def _decodificar(contenido: bytes) -> str:
    for codificacion in ("utf-8-sig", "cp1252"):
        try:
            return contenido.decode(codificacion)
        except UnicodeDecodeError:
            continue
    return contenido.decode("latin-1")


def _delimitador(texto: str) -> str:
    primera = next((linea for linea in texto.splitlines() if linea.strip()), "")
    cuentas = {d: primera.count(d) for d in (",", ";", "\t", "|")}
    mejor = max(cuentas, key=lambda d: cuentas[d])
    return mejor if cuentas[mejor] else ","


def _tabla_desde_filas(filas: list[list[Any]], formato: str, delimitador: str | None) -> Tabla:
    """La primera fila con al menos dos celdas llenas es el encabezado; antes puede haber un título."""
    indice = next((i for i, f in enumerate(filas) if sum(1 for c in f if _texto(c)) >= 2), None)
    if indice is None:
        raise ValorInvalido("El archivo no tiene una fila de encabezados reconocible.")
    encabezados = [_texto(c) for c in filas[indice]]
    ancho = len(encabezados)
    cuerpo: list[tuple[int, list[Any]]] = []
    en_blanco = 0
    for numero, fila in enumerate(filas[indice + 1:], start=indice + 2):
        celdas = list(fila[:ancho]) + [None] * (ancho - len(fila))
        if not any(_texto(c) for c in celdas):
            en_blanco += 1
            continue
        cuerpo.append((numero, celdas))
    if len(cuerpo) > LIMITE_DE_FILAS:
        raise ValorInvalido(f"El archivo pasa del límite de {LIMITE_DE_FILAS} filas.")
    return Tabla(formato, delimitador, encabezados, cuerpo, en_blanco)


def leer_tabla(nombre_archivo: str, contenido: bytes) -> Tabla:
    nombre = (nombre_archivo or "").lower()
    if not contenido:
        raise ValorInvalido("El archivo está vacío.")
    if nombre.endswith(".xlsx"):
        try:
            from openpyxl import load_workbook
        except ImportError:  # pragma: no cover - openpyxl está en requirements.txt
            raise ValorInvalido("Falta openpyxl para leer XLSX.") from None
        try:
            libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
        except Exception:
            raise ValorInvalido("El archivo no es un XLSX válido.") from None
        try:
            filas = [list(f) for f in libro.worksheets[0].iter_rows(values_only=True)]
        finally:
            libro.close()
        return _tabla_desde_filas(filas, "xlsx", None)
    if nombre.endswith((".csv", ".txt")):
        texto = _decodificar(contenido)
        delimitador = _delimitador(texto)
        return _tabla_desde_filas(list(csv.reader(io.StringIO(texto), delimiter=delimitador)), "csv", delimitador)
    raise ValorInvalido("Solo se leen archivos CSV o XLSX.")


# ----------------------------------------------------------------- mapeo

def proponer_mapeo(encabezados: list[str]) -> list[dict[str, Any]]:
    """Una propuesta por columna: el campo de TRAZA o None si el sistema no tiene certeza.

    Si dos columnas apuntan al mismo campo gana la primera y la otra queda sin mapear.
    """
    usados: set[str] = set()
    propuesta: list[dict[str, Any]] = []
    for posicion, encabezado in enumerate(encabezados):
        campo = ALIAS.get(clave_de_encabezado(encabezado))
        if campo in usados:
            campo = None
        if campo is not None:
            usados.add(campo)
        propuesta.append({"posicion": posicion, "encabezado": encabezado, "campo": campo})
    return propuesta


def forma_de_celda(valor: Any) -> str:
    """Dígitos como 9, letras como a o A: lo único que vería un modelo de lenguaje (ADR 0011)."""
    texto = _texto(valor)
    return re.sub(r"[A-ZÁÉÍÓÚÑÜ]", "A", re.sub(r"[a-záéíóúñü]", "a", re.sub(r"\d", "9", texto)))


# ------------------------------------------------------------ normalización

def _fecha(texto: str, original: Any) -> str | None:
    if isinstance(original, datetime):
        return original.date().isoformat()
    if isinstance(original, date):
        return original.isoformat()
    for patron, orden in ((r"(\d{4})-(\d{1,2})-(\d{1,2})", (0, 1, 2)), (r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", (2, 1, 0))):
        m = re.fullmatch(patron, texto)
        if m:
            partes = [int(m.group(i + 1)) for i in orden]
            try:
                return date(partes[0], partes[1], partes[2]).isoformat()
            except ValueError:
                return None
    return None


def _monto(texto: str, original: Any) -> int | None:
    """Pesos enteros desde "$ 1.500.000", "150000", "300.000,00" o un número de la hoja."""
    if isinstance(original, bool):
        return None
    if isinstance(original, (int, float)):
        return int(original) if float(original).is_integer() else None
    limpio = re.sub(r"(?i)cop|\$|\s", "", texto)
    if not re.fullmatch(r"-?[\d.,]+", limpio):
        return None
    entero, coma, decimales = limpio.partition(",")
    if coma and decimales.strip("0"):
        return None  # centavos: no se redondea en silencio
    if not re.fullmatch(r"-?\d{1,3}(\.\d{3})+|-?\d+", entero):
        return None
    return int(entero.replace(".", ""))


def _telefono(texto: str) -> str | None:
    digitos = re.sub(r"\D", "", texto)
    if re.sub(r"[\d\s+().-]", "", texto) or not 7 <= len(digitos) <= 12:
        return None
    return digitos


def _documento(tipo: str, numero: str) -> tuple[str, str] | None:
    """(tipo, número) normalizados, o None si no son un documento. Debe traer al menos un dígito."""
    try:
        t = seudonimo.normalizar_tipo(tipo or "CC")
        n = seudonimo.normalizar_numero(numero)
    except seudonimo.DocumentoInvalido:
        return None
    return (t, n) if any(c.isdigit() for c in n) else None


def _estado(texto: str) -> str | None:
    clave = sin_tildes(texto).lower().strip()
    if not clave:
        return None
    if clave in _ENTREGADO:
        return "entregado"
    if clave in _NO_ENTREGADO:
        return "no entregado"
    return clave


def validar(tabla: Tabla, mapeo: list[dict[str, Any]]) -> Validacion:
    """Valida cada fila. Las que tienen un problema no se guardan: salen con su motivo."""
    posicion = {m["campo"]: m["posicion"] for m in mapeo if m["campo"]}
    resultado = Validacion()
    vistas: dict[tuple, int] = {}
    for numero, celdas in tabla.filas:
        crudo = {c: celdas[p] for c, p in posicion.items()}
        texto = {c: _texto(v) for c, v in crudo.items()}
        problemas: list[tuple[str, str]] = []
        for campo in OBLIGATORIOS:
            if campo not in posicion:
                problemas.append((campo, "la columna no está mapeada"))
            elif not texto[campo]:
                problemas.append((campo, "es obligatorio y viene vacío"))
        documento = None
        if texto.get("numero_documento"):
            documento = _documento(texto.get("tipo_documento", ""), texto["numero_documento"])
            if documento is None:
                problemas.append(("numero_documento", "documento inválido"))
        fecha = None
        if texto.get("fecha"):
            fecha = _fecha(texto["fecha"], crudo["fecha"])
            if fecha is None:
                problemas.append(("fecha", "fecha inválida"))
        monto = None
        if texto.get("monto_cop"):
            monto = _monto(texto["monto_cop"], crudo["monto_cop"])
            if monto is None:
                problemas.append(("monto_cop", "monto inválido o con centavos"))
            elif monto < 0:
                problemas.append(("monto_cop", "el monto no puede ser negativo"))
        telefono = None
        if texto.get("telefono"):
            telefono = _telefono(texto["telefono"])
            if telefono is None:
                problemas.append(("telefono", "teléfono inválido"))
        apoyo = sin_tildes(texto.get("tipo_apoyo", "")).lower().strip()
        tipo_apoyo = _APOYO_POR_ALIAS.get(apoyo, texto.get("tipo_apoyo", "").lower().strip())
        valores = {
            "tipo_documento": documento[0] if documento else None,
            "numero_documento": documento[1] if documento else None,
            "nombre": texto.get("nombre") or None,
            "telefono": telefono,
            "negocio": texto.get("negocio") or None,
            "ciudad": texto.get("ciudad") or None,
            "direccion": texto.get("direccion") or None,
            "tipo_apoyo": tipo_apoyo or None,
            "descripcion": texto.get("descripcion") or None,
            "monto_cop": monto,
            "fecha": fecha,
            "estado_entrega": _estado(texto.get("estado_entrega", "")),
        }
        if not problemas:
            clave = (valores["numero_documento"] or valores["nombre"], valores["tipo_apoyo"], fecha, monto)
            if clave in vistas and clave[0]:
                problemas.append(("fila", f"duplicada de la fila {vistas[clave]}"))
            else:
                vistas[clave] = numero
        if problemas:
            resultado.errores.append({"fila": numero, "problemas": [{"campo": c, "motivo": m} for c, m in problemas]})
        else:
            resultado.validas.append({"fila": numero, **valores})
    return resultado
