"""Lector de XLSX con zipfile y xml.etree: sin macros, sin vínculos externos y con topes de tamaño."""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date, timedelta
from xml.etree import ElementTree

from .limites import (
    MAX_BYTES_DESCOMPRIMIDOS,
    MAX_BYTES_POR_ENTRADA,
    MAX_COLUMNAS,
    MAX_ENTRADAS_ZIP,
    MAX_FILAS,
    MAX_RAZON_DE_COMPRESION,
    MENSAJE_MUCHAS_COLUMNAS,
    MENSAJE_MUCHAS_FILAS,
    MENSAJE_XLSX_ILEGIBLE,
    MENSAJE_XLSX_PELIGROSO,
    ArchivoInvalido,
    validar_tabla,
)
from .tabla import TablaLeida

# --- CONSTANTS ------------------------------------------------------------

FIRMA_ZIP = b"PK\x03\x04"
ENTRADAS_PROHIBIDAS = ("xl/vbaproject.bin", "xl/externallinks/")
MARCAS_DE_DTD = (b"<!doctype", b"<!entity")
NS_HOJA = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
NS_RELACION = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
NS_PAQUETE = "{http://schemas.openxmlformats.org/package/2006/relationships}"
RUTA_LIBRO = "xl/workbook.xml"
RUTA_RELACIONES = "xl/_rels/workbook.xml.rels"
RUTA_TEXTOS = "xl/sharedStrings.xml"
RUTA_ESTILOS = "xl/styles.xml"
EPOCA_EXCEL = date(1899, 12, 30)
PRIMER_FORMATO_FECHA_INCORPORADO = 14
FIN_FORMATOS_FECHA_INCORPORADOS = 23
FORMATOS_FECHA_HORA_INCORPORADOS = frozenset({45, 46, 47})
FORMATOS_DE_FECHA_INCORPORADOS = frozenset(range(PRIMER_FORMATO_FECHA_INCORPORADO, FIN_FORMATOS_FECHA_INCORPORADOS)) | FORMATOS_FECHA_HORA_INCORPORADOS
INDICE_PRIMER_ELEMENTO = 0
INDICE_INICIAL_EXCEL = 1
INDICE_SIN_COLUMNA = -1
VALOR_INICIAL_COLUMNA = 0
TAMANO_VACIO = 0
PATRON_FORMATO_DE_FECHA = re.compile(r"[dmy]", re.IGNORECASE)
PATRON_REFERENCIA = re.compile(r"([A-Z]+)")
LETRAS_DEL_ALFABETO = 26
VALORES_BOOLEANOS = {"0": "FALSE", "1": "TRUE"}


# --- HELPERS --------------------------------------------------------------

# Checks the ZIP signature, entry count, compression ratio, and prohibited entries before extraction.
def _revisar_zip(archivo: zipfile.ZipFile) -> None:
    entradas = archivo.infolist()
    # 1. Too many entries is a classic zip-bomb shape.
    if len(entradas) > MAX_ENTRADAS_ZIP:
        raise ArchivoInvalido(MENSAJE_XLSX_PELIGROSO)
    total_descomprimido = 0
    for entrada in entradas:
        nombre = entrada.filename.lower()
        # 2. Macros and external links can run code or reach other files, so we refuse them.
        if any(nombre == prohibida or nombre.startswith(prohibida) for prohibida in ENTRADAS_PROHIBIDAS):
            raise ArchivoInvalido(MENSAJE_XLSX_PELIGROSO)
        # 3. Cap each entry and reject high compression ratios before reading its payload.
        if entrada.file_size > MAX_BYTES_POR_ENTRADA:
            raise ArchivoInvalido(MENSAJE_XLSX_PELIGROSO)
        if entrada.file_size > TAMANO_VACIO and (
            entrada.compress_size == 0 or entrada.file_size / entrada.compress_size > MAX_RAZON_DE_COMPRESION
        ):
            raise ArchivoInvalido(MENSAJE_XLSX_PELIGROSO)
        total_descomprimido += entrada.file_size
    # 4. Cap the total declared size; the real read is capped again below because headers can lie.
    if total_descomprimido > MAX_BYTES_DESCOMPRIMIDOS:
        raise ArchivoInvalido(MENSAJE_XLSX_PELIGROSO)


# Reads one ZIP entry within the byte limit and rejects DTDs and entities.
def _leer_entrada(archivo: zipfile.ZipFile, nombre: str, *, obligatoria: bool = True) -> bytes | None:
    try:
        with archivo.open(nombre) as entrada:
            # 1. Read one byte more than the cap so a lying header cannot sneak a huge payload.
            datos = entrada.read(MAX_BYTES_DESCOMPRIMIDOS + 1)
    except KeyError:
        if obligatoria:
            raise ArchivoInvalido(MENSAJE_XLSX_ILEGIBLE) from None
        return None
    if len(datos) > MAX_BYTES_DESCOMPRIMIDOS:
        raise ArchivoInvalido(MENSAJE_XLSX_PELIGROSO)
    # 2. DTDs and entities allow expansion attacks, and no real workbook needs them.
    cabecera = datos.lower().replace(b"\x00", b"")
    if any(marca in cabecera for marca in MARCAS_DE_DTD):
        raise ArchivoInvalido(MENSAJE_XLSX_PELIGROSO)
    return datos


# Creates an iterator of XML end events.
def _eventos_xml(datos: bytes):
    return ElementTree.iterparse(io.BytesIO(datos), events=("end",))


# Joins text from an <si> or <is> element and ignores phonetic annotations.
def _texto_de_cadena(elemento: ElementTree.Element) -> str:
    partes = []
    for hijo in elemento:
        if hijo.tag == f"{NS_HOJA}t":
            partes.append(hijo.text or "")
        elif hijo.tag == f"{NS_HOJA}r":
            partes.extend(t.text or "" for t in hijo.findall(f"{NS_HOJA}t"))
    return "".join(partes)


# Loads shared workbook strings in order.
def _cargar_textos(archivo: zipfile.ZipFile) -> list[str]:
    datos = _leer_entrada(archivo, RUTA_TEXTOS, obligatoria=False)
    if datos is None:
        return []
    return [_texto_de_cadena(elemento) for _, elemento in _eventos_xml(datos) if elemento.tag == f"{NS_HOJA}si"]


# Returns style indexes that use date formats.
def _cargar_estilos_de_fecha(archivo: zipfile.ZipFile) -> frozenset[int]:
    datos = _leer_entrada(archivo, RUTA_ESTILOS, obligatoria=False)
    if datos is None:
        return frozenset()
    raiz = ElementTree.fromstring(datos)
    # 1. Custom number formats count as dates when their code uses d, m or y letters.
    formatos_propios = {
        int(formato.get("numFmtId", "-1")): formato.get("formatCode", "")
        for formato in raiz.iter(f"{NS_HOJA}numFmt")
    }
    bloque = raiz.find(f"{NS_HOJA}cellXfs")
    estilos: list[ElementTree.Element] = list(bloque) if bloque is not None else []
    # 2. The position inside cellXfs is the style index that cells point to with the s attribute.
    return frozenset(
        posicion
        for posicion, estilo in enumerate(estilos)
        if _es_formato_de_fecha(int(estilo.get("numFmtId", "0")), formatos_propios)
    )


# Checks whether a number format is a built-in or custom date format.
def _es_formato_de_fecha(formato: int, formatos_propios: dict[int, str]) -> bool:
    if formato in FORMATOS_DE_FECHA_INCORPORADOS:
        return True
    return bool(PATRON_FORMATO_DE_FECHA.search(formatos_propios.get(formato, "")))


# Lists workbook sheets as name and ZIP-path pairs.
def _listar_hojas(archivo: zipfile.ZipFile) -> list[tuple[str, str]]:
    libro = _leer_entrada(archivo, RUTA_LIBRO)
    relaciones = _leer_entrada(archivo, RUTA_RELACIONES)
    destinos = {
        relacion.get("Id", ""): relacion.get("Target", "")
        for _, relacion in _eventos_xml(relaciones)
        if relacion.tag == f"{NS_PAQUETE}Relationship"
    }
    hojas = []
    for _, hoja in _eventos_xml(libro):
        if hoja.tag != f"{NS_HOJA}sheet":
            continue
        destino = destinos.get(hoja.get(f"{NS_RELACION}id", ""), "")
        ruta = destino.lstrip("/") if destino.startswith("/") else f"xl/{destino}"
        hojas.append((hoja.get("name", ""), ruta))
    return hojas


# Converts a cell column reference such as C5 to a zero-based index.
def _indice_de_columna(referencia: str) -> int:
    letras = PATRON_REFERENCIA.match(referencia or "")
    if not letras:
        return -1
    indice = VALOR_INICIAL_COLUMNA
    for letra in letras.group(1):
        indice = indice * LETRAS_DEL_ALFABETO + (ord(letra) - ord("A") + INDICE_INICIAL_EXCEL)
    return indice - INDICE_INICIAL_EXCEL


# Converts an Excel serial date to an ISO date.
def _serie_a_fecha(valor: str) -> str:
    try:
        return (EPOCA_EXCEL + timedelta(days=int(float(valor)))).isoformat()
    except (ValueError, OverflowError):
        return valor


# Reads a cell value and reports whether its formula has no cached value.
def _valor_de_celda(
    celda: ElementTree.Element, textos: list[str], estilos_de_fecha: frozenset[int]
) -> tuple[str, bool]:
    tipo = celda.get("t", "n")
    valor = celda.find(f"{NS_HOJA}v")
    texto = valor.text if valor is not None and valor.text is not None else ""
    # 1. A formula never gets evaluated: we take the cached <v> or nothing at all.
    if celda.find(f"{NS_HOJA}f") is not None and not texto:
        return "", True
    if tipo == "s" and texto:
        indice = int(texto)
        return (textos[indice] if indice < len(textos) else ""), False
    if tipo == "inlineStr":
        cadena = celda.find(f"{NS_HOJA}is")
        return (_texto_de_cadena(cadena) if cadena is not None else ""), False
    if tipo == "b":
        return VALORES_BOOLEANOS.get(texto, texto), False
    # 2. Numbers in a date-formatted cell become ISO dates; everything else stays literal text.
    if tipo == "n" and texto and int(celda.get("s", str(INDICE_SIN_COLUMNA))) in estilos_de_fecha:
        return _serie_a_fecha(texto), False
    return texto, False


# Reads worksheet rows as text, fills column gaps, and marks formulas without cached values.
def _leer_hoja(
    datos: bytes, textos: list[str], estilos_de_fecha: frozenset[int]
) -> tuple[list[list[str]], frozenset[int]]:
    filas: list[list[str]] = []
    con_formula_sin_valor: set[int] = set()
    for _, elemento in _eventos_xml(datos):
        if elemento.tag != f"{NS_HOJA}row":
            continue
        fila: list[str] = []
        sin_valor = False
        for celda in elemento.findall(f"{NS_HOJA}c"):
            columna = _indice_de_columna(celda.get("r", ""))
            if columna >= MAX_COLUMNAS:
                raise ArchivoInvalido(MENSAJE_MUCHAS_COLUMNAS)
            valor, formula_vacia = _valor_de_celda(celda, textos, estilos_de_fecha)
            sin_valor = sin_valor or formula_vacia
            posicion = columna if columna >= VALOR_INICIAL_COLUMNA else len(fila)
            fila.extend([""] * (posicion + INDICE_INICIAL_EXCEL - len(fila)))
            fila[posicion] = valor
        elemento.clear()
        if not any(celda.strip() for celda in fila) and not sin_valor:
            continue
        if len(filas) >= MAX_FILAS:
            raise ArchivoInvalido(MENSAJE_MUCHAS_FILAS)
        if sin_valor:
            con_formula_sin_valor.add(len(filas))
        filas.append(fila)
    return filas, frozenset(con_formula_sin_valor)


# --- MAIN -----------------------------------------------------------------

# Reads an XLSX sheet or returns available sheets when a choice is required.
def leer_xlsx(contenido: bytes, hoja: str | None = None) -> TablaLeida:
    # 1. Check the zip signature first, so a renamed pdf or xls fails with a clear message.
    if not contenido.startswith(FIRMA_ZIP):
        raise ArchivoInvalido(MENSAJE_XLSX_ILEGIBLE)
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as archivo:
            # 2. Safety checks before inflating anything.
            _revisar_zip(archivo)
            hojas = _listar_hojas(archivo)
            nombres = [nombre for nombre, _ in hojas]
            if not hojas:
                raise ArchivoInvalido(MENSAJE_XLSX_ILEGIBLE)
            # 3. Several sheets and no choice yet: hand the list back, never guess.
            elegida = hoja if hoja is not None else (nombres[INDICE_PRIMER_ELEMENTO] if len(hojas) == INDICE_INICIAL_EXCEL else None)
            if elegida is None:
                return TablaLeida(filas=[], hojas=nombres, requiere_elegir_hoja=True)
            if elegida not in nombres:
                raise ArchivoInvalido(f"La hoja «{elegida}» no existe en el archivo.")
            ruta = dict(hojas)[elegida]
            # 4. Read the chosen sheet with shared strings and date styles, capped like every entry.
            datos = _leer_entrada(archivo, ruta)
            filas, sin_valor = _leer_hoja(datos, _cargar_textos(archivo), _cargar_estilos_de_fecha(archivo))
    except ArchivoInvalido:
        raise
    except (zipfile.BadZipFile, ElementTree.ParseError, ValueError) as error:
        raise ArchivoInvalido(MENSAJE_XLSX_ILEGIBLE) from error
    # 5. Same row, column and cell limits as the CSV reader.
    validar_tabla(filas)
    return TablaLeida(filas=filas, hojas=nombres, hoja=elegida, filas_con_formula_sin_valor=sin_valor)
