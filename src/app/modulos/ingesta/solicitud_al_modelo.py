"""Frontera con la IA: arma el único texto que podría salir hacia un modelo, sin datos personales."""

from __future__ import annotations

import re

from .formas import clave_de_comparacion, forma_de_celda
from .mapeo import CAMPOS_DESTINO, CIUDADES, MUESTRA_DE_FILAS, TIPOS_DE_APOYO

# --- CONSTANTS ------------------------------------------------------------

MAX_CARACTERES_ENCABEZADO = 60
PROPORCION_MAXIMA_DE_ENCABEZADOS_DESCONOCIDOS = 0.5
MAX_FILAS_MUESTRA_MODELO = 5
INDICE_PRESENTACION_INICIAL = 1
INDICE_PRIMERA_FILA_MUESTRA = 0
MUESTRA_PARA_EL_MODELO = min(MUESTRA_DE_FILAS, MAX_FILAS_MUESTRA_MODELO)
_PATRON_CARACTERES_DE_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
_PATRON_PALABRA_O_NUMERO = re.compile(r"[^\W\d_]+|\d+")
_PATRON_PALABRAS = re.compile(r"[^\W\d_]+")
_VOCABULARIO_ENCABEZADOS = frozenset({
    "nombre", "apellido", "completo", "comerciante", "beneficiario", "persona", "titular",
    "representante", "negocio", "comercio", "establecimiento", "empresa", "razon", "social",
    "documento", "cedula", "identificacion", "nit", "tipo", "numero", "telefono", "celular",
    "correo", "email", "ciudad", "municipio", "barrio", "comuna", "direccion", "ubicacion",
    "apoyo", "ayuda", "programa", "descripcion", "monto", "valor", "fecha", "estado",
    "entrega", "entregado", "entregada", "fuente", "origen", "observacion", "observaciones",
    "notas", "nota", "comentario", "comentarios", "zona", "id", "total", "cantidad", "contacto",
    "codigo", "dato", "datos", "registro", "archivo", "hoja", "fila", "columna", "dia", "mes", "ano",
    "hora", "nro", "no", "cod", "item", "detalle", "local", "movil", "whatsapp", "tel", "dir", "doc", "cc",
})
_PALABRAS_DE_ENLACE = frozenset({
    "de", "del", "la", "el", "los", "las", "y", "e", "o", "en", "por", "para", "a", "al", "con", "sin",
})


# Words that may reach the model as they are: TRAZA's own fields, synonyms, cities and support types.
def _palabras_del_catalogo() -> frozenset[str]:
    textos = [*CIUDADES, *TIPOS_DE_APOYO]
    for campo in CAMPOS_DESTINO:
        textos += [campo.nombre, campo.etiqueta, *campo.sinonimos]
    return frozenset(clave_de_comparacion(palabra) for texto in textos for palabra in _PATRON_PALABRAS.findall(texto))


PALABRAS_PERMITIDAS = (
    _VOCABULARIO_ENCABEZADOS | _PALABRAS_DE_ENLACE | _palabras_del_catalogo()
)


# --- HELPERS --------------------------------------------------------------

# Removes controls and limits the length of a header before looking at its words.
def _limpiar(encabezado: str) -> str:
    return _PATRON_CARACTERES_DE_CONTROL.sub(" ", str(encabezado or "")).strip()[:MAX_CARACTERES_ENCABEZADO]


# The words of a header that are not part of the known vocabulary of column names.
def _palabras_desconocidas(limpio: str) -> list[str]:
    return [palabra for palabra in _PATRON_PALABRAS.findall(limpio) if clave_de_comparacion(palabra) not in PALABRAS_PERMITIDAS]


# When most headers are made of unknown words, the first row is almost surely a record (a name, a business,
# a street), not a header row: then no unknown word may reach the model.
def _parece_un_registro(encabezados: list[str]) -> bool:
    con_texto = [limpio for limpio in map(_limpiar, encabezados) if limpio]
    if not con_texto:
        return False
    con_desconocidas = sum(1 for limpio in con_texto if _palabras_desconocidas(limpio))
    return con_desconocidas / len(con_texto) > PROPORCION_MAXIMA_DE_ENCABEZADOS_DESCONOCIDOS


# Sanitizes a header (#43). Digits always leave only their shape. A word of the vocabulary goes as it is. One unknown
# word alone may be a legitimate column name ("Rubro"), which is what the model is for, so it goes too, unless the
# header has an "@" or the file looks like a record; two or more unknown words are a name or free text and leave only
# their shape.
def _encabezado_seguro(encabezado: str, *, es_registro: bool = False) -> str:
    limpio = _limpiar(encabezado)
    conservar_la_unica = not es_registro and "@" not in limpio and len(_palabras_desconocidas(limpio)) <= 1

    def proteger(coincidencia: re.Match[str]) -> str:
        token = coincidencia.group(0)
        if token[0].isdigit():
            return forma_de_celda(token)
        if conservar_la_unica or clave_de_comparacion(token) in PALABRAS_PERMITIDAS:
            return token
        return forma_de_celda(token)

    return _PATRON_PALABRA_O_NUMERO.sub(proteger, limpio)


# --- MAIN -----------------------------------------------------------------

# Builds the model request from headers, TRAZA catalogs, and cell shapes only.
def construir_solicitud(encabezados: list[str], filas: list[list[str]]) -> str:
    lineas = [
        "Propón a qué campo de TRAZA corresponde cada columna. Responde solo con el campo o 'sin mapear'.",
        "Campos de TRAZA: " + ", ".join(campo.nombre for campo in CAMPOS_DESTINO),
        "Ciudades de TRAZA: " + ", ".join(CIUDADES),
        "Tipos de apoyo de TRAZA: " + ", ".join(TIPOS_DE_APOYO),
    ]
    es_registro = _parece_un_registro(encabezados)
    for columna, encabezado in enumerate(encabezados):
        # 1. Only the shape of each sample cell goes out (Aaa, 9999999999), never the cell itself.
        formas = [
            forma_de_celda(fila[columna]) for fila in filas[INDICE_PRIMERA_FILA_MUESTRA:MUESTRA_PARA_EL_MODELO] if columna < len(fila)
        ]
        lineas.append(
            f"Columna {columna + INDICE_PRESENTACION_INICIAL}: encabezado «{_encabezado_seguro(encabezado, es_registro=es_registro)}»; "
            f"formas: {', '.join(formas)}"
        )
    return "\n".join(lineas)
