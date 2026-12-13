"""Lectura por reglas de la respuesta a una pregunta concreta del chat (issue #23).

Con la extracción apagada (sin llave, aviso rechazado o proveedor caído) el chat pregunta campo
por campo y lee cada respuesta con estas reglas. También valida contra el catálogo lo que
sugiere el modelo: un valor que no está en el catálogo se descarta, no se aproxima (regla 7).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

# Palabras con que una persona nombra cada afectación del catálogo del registro web.
SINONIMOS_AFECTACION: Mapping[str, tuple[str, ...]] = {
    "local_destruido": (
        "destrui", "destrozad", "se cayo", "se me cayo", "colaps", "derrumb", "inutiliz", "se vino abajo",
        "grieta", "inund", "humedad", "sin techo", "techo", "inutilizable",
    ),
    "inventario_perdido": ("inventario", "mercancia", "mercaderia", "productos", "surtido", "se perdio todo"),
    "equipos_danados": (
        "equipo", "herramienta", "maquina", "nevera", "horno", "vitrina", "computador",
        "sin luz", "sin energia", "se dano",
    ),
    "perdida_ingresos": (
        "ingreso", "ventas", "no he podido vender", "no puedo vender", "sin trabajar", "cerrado",
        "no vendo", "perdi el trabajo",
    ),
}
SINONIMOS_DOCUMENTO: Mapping[str, tuple[str, ...]] = {
    "CC": ("cc", "c c", "cedula", "cedula de ciudadania"),
    "CE": ("ce", "c e", "cedula de extranjeria"),
    "TI": ("ti", "t i", "tarjeta de identidad"),
    "PA": ("pa", "p a", "pasaporte"),
    "PPT": ("ppt", "p p t", "permiso por proteccion temporal"),
}
SINONIMOS_NECESIDAD: Mapping[str, tuple[str, ...]] = {
    "reparacion_local": ("reparar el local", "reparacion", "arreglar el local", "reconstruir"),
    "inventario_materia_prima": ("materia prima", "surtir", "inventario"),
    "equipos_herramientas": ("equipos", "herramientas", "maquinas"),
    "capital_trabajo": ("capital", "plata para", "dinero para", "credito", "prestamo"),
}
AFIRMACIONES = frozenset({"si", "sí", "acepto", "de acuerdo", "claro", "ok", "listo", "confirmar", "confirmo", "esta bien", "correcto", "dale"})
# El consentimiento (aviso previo y aviso de tratamiento) se da solo con estas palabras.
ACEPTACIONES = frozenset({"si", "sí", "acepto", "confirmo", "si acepto", "sí acepto"})
NEGACIONES = frozenset({"no", "no acepto", "rechazo", "no gracias"})


def normalizar(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto or "") if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s#-]", " ", sin_tildes.lower())).strip()


def es_afirmacion(texto: str) -> bool:
    return normalizar(texto) in {normalizar(a) for a in AFIRMACIONES}


def es_aceptacion(texto: str) -> bool:
    return normalizar(texto) in {normalizar(a) for a in ACEPTACIONES}


def es_negacion(texto: str) -> bool:
    return normalizar(texto) in {normalizar(n) for n in NEGACIONES}


def ciudad(texto: str, ciudades: Sequence[str]) -> str | None:
    t = f" {normalizar(texto)} "
    halladas = [c for c in ciudades if f" {normalizar(c)} " in t]
    return halladas[0] if len(halladas) == 1 else None


def _alias_barrio(nombre: str) -> set[str]:
    """Formas con que una persona puede nombrar un barrio: completa, sin paréntesis y su alias."""
    completo = normalizar(nombre)
    base = normalizar(re.sub(r"\(.*?\)", "", nombre or ""))
    alias = {completo}
    if base:
        alias.add(base)
    for dentro in re.findall(r"\((.*?)\)", nombre or ""):
        token = normalizar(dentro)
        if token:
            alias.add(token)
    return alias


def barrio(texto: str, barrios: Sequence[Mapping[str, str]]) -> str | None:
    """Código del barrio si el texto nombra uno solo, aunque no diga el paréntesis.

    "San Pedro", "san pedro centro" y "Cali, San Pedro" apuntan a "San Pedro (Centro)";
    "Centro" apunta a ese barrio en Cali y al barrio Centro en Pereira y Manizales.
    Si el texto puede ser dos barrios, se vuelve a preguntar en vez de adivinar.
    """
    t = normalizar(texto)
    if not t:
        return None
    exactos = [
        b["codigo"] for b in barrios
        if t in _alias_barrio(b["nombre"]) or normalizar(b["codigo"]) == t
    ]
    if len(exactos) == 1:
        return exactos[0]
    candidatos: list[str] = []
    for b in barrios:
        for nombre in _alias_barrio(b["nombre"]):
            if len(nombre) < 4:
                continue
            if (
                f" {nombre} " in f" {t} "
                or t.startswith(nombre + " ")
                or nombre.startswith(t + " ")
            ):
                candidatos.append(b["codigo"])
                break
    unicos = list(dict.fromkeys(candidatos))
    return unicos[0] if len(unicos) == 1 else None


def _codigos(texto: str, catalogo: Sequence[Mapping[str, str]], sinonimos: Mapping[str, tuple[str, ...]]) -> list[str]:
    t = normalizar(texto)
    hallados = []
    for item in catalogo:
        codigo = item["codigo"]
        claves = (normalizar(item.get("etiqueta", "")), *(normalizar(s) for s in sinonimos.get(codigo, ())))
        if any(c and c in t for c in claves):
            hallados.append(codigo)
    return hallados


def afectaciones(texto: str, catalogo: Sequence[Mapping[str, str]]) -> list[str]:
    return _codigos(texto, catalogo, SINONIMOS_AFECTACION)


def necesidades(texto: str, catalogo: Sequence[Mapping[str, str]]) -> list[str]:
    return _codigos(texto, catalogo, SINONIMOS_NECESIDAD)


def solo_cifras(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def documento(texto: str, tipos: Sequence[Mapping[str, str]]) -> tuple[str | None, str | None]:
    """Tipo y número de documento en un solo mensaje ("CC 12345678", "cédula 123...")."""
    t = normalizar(texto)
    hallados: list[str] = []
    for item in tipos:
        codigo = str(item.get("codigo", "")).upper()
        claves = (
            normalizar(codigo),
            normalizar(item.get("etiqueta", "")),
            *(normalizar(s) for s in SINONIMOS_DOCUMENTO.get(codigo, ())),
        )
        if any(c and re.search(rf"(?<!\w){re.escape(c)}(?=\d|\b)", t) for c in claves):
            hallados.append(codigo)
    tipo = hallados[0] if len(hallados) == 1 else None
    numero = solo_cifras(texto)
    return tipo, numero if len(numero) >= 3 else None


def texto_libre(texto: str, maximo: int = 150) -> str | None:
    limpio = re.sub(r"\s+", " ", (texto or "").strip())
    return limpio[:maximo] if limpio else None


def por_numero(texto: str, opciones: Sequence[Mapping[str, str]]) -> Mapping[str, str] | None:
    """La opción que la persona eligió con un número de la lista (1, 2, 3...)."""
    limpio = (texto or "").strip().rstrip(".")
    if not limpio.isdigit():
        return None
    indice = int(limpio) - 1
    return opciones[indice] if 0 <= indice < len(opciones) else None


def sugerencias_validas(sugeridas: Mapping[str, Any], catalogo: Mapping[str, Any], ciudad_actual: str | None) -> dict[str, Any]:
    """Conserva de lo que propone el modelo solo lo que cabe en el catálogo; lo demás no se supone."""
    validas: dict[str, Any] = {}
    for campo in ("nombre", "nombre_negocio", "direccion", "detalle_libre"):
        valor = sugeridas.get(campo)
        if isinstance(valor, str) and valor.strip():
            validas[campo] = texto_libre(valor, 500 if campo == "detalle_libre" else 150)
    c = sugeridas.get("ciudad")
    if isinstance(c, str) and c.strip():
        hallada = ciudad(c, catalogo.get("ciudades", ()))
        if hallada:
            validas["ciudad"] = hallada
    destino = validas.get("ciudad") or ciudad_actual
    b = sugeridas.get("barrio")
    if destino and isinstance(b, str) and b.strip():
        codigo = barrio(b, catalogo.get("barrios", {}).get(destino, ()))
        if codigo:
            validas["barrio"] = codigo
    for campo, nombre_catalogo in (("afectaciones", "afectaciones"), ("necesidades", "necesidades")):
        valores = sugeridas.get(campo)
        if isinstance(valores, (list, tuple)):
            admitidos = {i["codigo"] for i in catalogo.get(nombre_catalogo, ())}
            elegidos = [v for v in valores if v in admitidos]
            if elegidos:
                validas[campo] = list(dict.fromkeys(elegidos))
    return validas
