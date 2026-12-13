"""Ayudas de prueba de la ingesta: arma XLSX y CSV ficticios en memoria."""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

# --- CONSTANTS ------------------------------------------------------------

LETRAS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
TIPO_CONTENIDO = (
    '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>'
)
NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PAQUETE = "http://schemas.openxmlformats.org/package/2006/relationships"
ESTILOS_CON_FECHA = (
    f'<styleSheet xmlns="{NS}"><cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="14"/></cellXfs></styleSheet>'
)


# --- HELPERS --------------------------------------------------------------

# Arma el XML de una celda de texto en línea (siempre texto, aunque empiece por "=").
def _celda_texto(referencia: str, valor: str) -> str:
    return f'<c r="{referencia}" t="inlineStr"><is><t>{escape(valor)}</t></is></c>'


# Arma el XML de una hoja a partir de filas; una celda puede ser texto, ("f", None) fórmula sin valor o ("fecha", serie).
def _xml_de_hoja(filas: list[list[object]]) -> str:
    xml_filas = []
    for numero, fila in enumerate(filas, start=1):
        celdas = []
        for posicion, valor in enumerate(fila):
            referencia = f"{LETRAS[posicion]}{numero}"
            if valor == ("f", None):
                celdas.append(f'<c r="{referencia}"><f>SUM(A1:A2)</f></c>')
            elif isinstance(valor, tuple) and valor[0] == "fecha":
                celdas.append(f'<c r="{referencia}" s="1"><v>{valor[1]}</v></c>')
            else:
                celdas.append(_celda_texto(referencia, str(valor)))
        xml_filas.append(f'<row r="{numero}">{"".join(celdas)}</row>')
    return f'<worksheet xmlns="{NS}"><sheetData>{"".join(xml_filas)}</sheetData></worksheet>'


# --- MAIN -----------------------------------------------------------------

# Construye un XLSX ficticio con una o más hojas {nombre: filas}.
def construir_xlsx(hojas: dict[str, list[list[object]]], *, extra: dict[str, bytes] | None = None) -> bytes:
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as archivo:
        archivo.writestr("[Content_Types].xml", TIPO_CONTENIDO)
        hojas_xml = "".join(
            f'<sheet name="{escape(nombre)}" sheetId="{i}" r:id="rId{i}"/>' for i, nombre in enumerate(hojas, start=1)
        )
        archivo.writestr(
            "xl/workbook.xml", f'<workbook xmlns="{NS}" xmlns:r="{NS_REL}"><sheets>{hojas_xml}</sheets></workbook>'
        )
        relaciones = "".join(
            f'<Relationship Id="rId{i}" Target="worksheets/hoja{i}.xml"/>' for i in range(1, len(hojas) + 1)
        )
        archivo.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{NS_PAQUETE}">{relaciones}</Relationships>')
        archivo.writestr("xl/styles.xml", ESTILOS_CON_FECHA)
        for i, filas in enumerate(hojas.values(), start=1):
            archivo.writestr(f"xl/worksheets/hoja{i}.xml", _xml_de_hoja(filas))
        for nombre, datos in (extra or {}).items():
            archivo.writestr(nombre, datos)
    return salida.getvalue()


# Construye un CSV ficticio en bytes con el separador y la codificación pedidos.
def construir_csv(filas: list[list[str]], *, separador: str = ",", codificacion: str = "utf-8") -> bytes:
    return "\n".join(separador.join(fila) for fila in filas).encode(codificacion)
