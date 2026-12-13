"""Cruce por reglas entre una oferta y un negocio (ADR 0016). Funciones puras, sin datos ni sesión.

El cruce no decide quién recibe: propone "posible elegible" con sus motivos y separa lo que
TRAZA no sabe del negocio (matrícula, certificado de afectación, población) como "por
confirmar". Una persona de la entidad lo revisa y confirma antes de avisar. No hay modelo de
lenguaje en este cruce: son reglas explícitas que cualquiera puede auditar.

Reglas que excluyen (si no se cumplen, la oferta no sale):
1. La oferta está publicada (no cerrada ni anulada).
2. Su alcance cubre la ciudad del negocio: todo el país, su departamento o su municipio.
3. Su sector incluye la actividad del negocio, o es para todos los sectores. Si la actividad
   no se reconoce, no excluye: queda por confirmar.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Any

# Ciudades de operación de TRAZA con su código DIVIPOLA (DANE): municipio y departamento.
CIUDADES: dict[str, tuple[str, str, str]] = {
    "cali": ("76001", "76", "Valle del Cauca"),
    "pereira": ("66001", "66", "Risaralda"),
    "manizales": ("17001", "17", "Caldas"),
}

ETIQUETAS_FOCO: dict[str, str] = {
    "credito": "Crédito",
    "dinero": "Apoyo en dinero",
    "garantia": "Garantía para crédito",
    "especie": "Apoyo en especie",
    "punto_de_venta": "Lugar para vender",
    "comercializacion": "Ventas y mercados",
    "asistencia_tecnica": "Asesoría",
    "formacion": "Formación",
    "proteccion_social": "Protección social",
    "otro": "Alivios y normas",
}

ETIQUETAS_NIVEL: dict[str, str] = {
    "nacional": "Gobierno nacional",
    "departamental": "Gobernación",
    "municipal": "Alcaldía",
    "sociedad_civil": "Sociedad civil",
    "privado": "Empresa privada",
}

# Entidades que ofrecen apoyo, para el filtro del catálogo. El oferente es texto libre y a veces
# nombra varias entidades ("MinCIT y Bancóldex"): una oferta sale bajo cada entidad que nombra.
# Cada patrón se busca en el oferente sin tildes ni mayúsculas. Una prueba exige que toda oferta
# del catálogo caiga al menos en una entidad: un oferente nuevo obliga a agregarlo aquí.
ENTIDADES: dict[str, tuple[str, str]] = {
    "alcaldia_armenia": ("Alcaldía de Armenia", r"alcaldia de armenia"),
    "alcaldia_cali": ("Alcaldía de Cali", r"alcaldia de cali"),
    "alcaldia_dosquebradas": ("Alcaldía de Dosquebradas", r"alcaldia de dosquebradas"),
    "alcaldia_manizales": ("Alcaldía de Manizales", r"alcaldia de manizales"),
    "alcaldia_pereira": ("Alcaldía de Pereira", r"alcaldia de pereira"),
    "alcaldia_quibdo": ("Alcaldía de Quibdó", r"alcaldia de quibdo"),
    "banco_agrario": ("Banco Agrario", r"banco agrario"),
    "bancoldex": ("Bancóldex", r"bancoldex"),
    "bancolombia": ("Bancolombia", r"bancolombia"),
    "cajas_compensacion": ("Cajas de compensación familiar", r"comfamiliar|comfandi|comfenalco|cajas de compensacion"),
    "camaras_comercio": ("Cámaras de comercio", r"camaras? de comercio"),
    "colpensiones": ("Colpensiones", r"colpensiones"),
    "cooperativas": ("Cooperativas de ahorro y crédito", r"cooperativas"),
    "dian": ("DIAN", r"\bdian\b"),
    "fenalco": ("Fenalco", r"\bfenalco\b"),
    "fng": ("Fondo Nacional de Garantías", r"fondo nacional de garantias|\bfng\b"),
    "fontur": ("Fontur", r"fontur"),
    "gobernacion_valle": ("Gobernación del Valle", r"gobernacion del valle"),
    "gobierno_nacional": ("Gobierno nacional", r"(?<!por el )gobierno nacional"),
    "innpulsa": ("iNNpulsa", r"innpulsa"),
    "mercado_libre": ("Mercado Libre", r"mercado libre"),
    "mincit": ("MinCIT", r"mincit"),
    "minhacienda": ("MinHacienda", r"minhacienda"),
    "mintrabajo": ("MinTrabajo", r"mintrabajo|ministerio del trabajo"),
    "nutresa_nubank": ("Grupo Nutresa y Nubank", r"nutresa|nubank"),
    "propacifico": ("Propacífico", r"propacifico"),
    "prosperidad_social": ("Prosperidad Social", r"prosperidad social"),
    "sena": ("SENA", r"\bsena\b"),
    "supersociedades": ("Superintendencia de Sociedades", r"superintendencia de sociedades"),
    "ungrd": ("UNGRD", r"\bungrd\b"),
}

ETIQUETAS_SECTOR: dict[str, str] = {
    "comercio": "comercio",
    "gastronomia": "gastronomía",
    "belleza": "belleza",
    "turismo": "turismo",
    "agropecuario": "agropecuario",
    "plaza_mercado": "plaza de mercado",
    "venta_ambulante": "venta ambulante",
    "servicios": "servicios",
}

ETIQUETAS_POBLACION: dict[str, str] = {
    "mujer": "mujeres",
    "joven": "jóvenes",
    "vivienda_afectada": "hogares con vivienda afectada",
    "beneficiario_prosperidad": "beneficiarios de Prosperidad Social",
    "sisben_abc": "personas en Sisbén A, B o C",
    "inscrito_ruvip": "inscritos en el registro de vendedores informales",
    "vendedor_informal": "vendedores informales",
    "afiliado_caja": "afiliados a una caja de compensación",
}

# Palabras de la actividad declarada que indican un sector. La actividad es texto libre.
_PALABRAS_SECTOR: tuple[tuple[str, str], ...] = (
    ("cafeteria", "gastronomia"), ("panaderia", "gastronomia"), ("restaurante", "gastronomia"),
    ("comida", "gastronomia"), ("asadero", "gastronomia"), ("heladeria", "gastronomia"),
    ("peluqueria", "belleza"), ("barberia", "belleza"), ("salon de belleza", "belleza"), ("estetica", "belleza"),
    ("manicure", "belleza"),
    ("hotel", "turismo"), ("hostal", "turismo"), ("turismo", "turismo"), ("artesania", "turismo"), ("artesanias", "turismo"),
    ("tienda", "comercio"), ("miscelanea", "comercio"), ("papeleria", "comercio"), ("ferreteria", "comercio"),
    ("venta", "comercio"), ("almacen", "comercio"), ("drogueria", "comercio"), ("artesania", "comercio"),
    ("minimercado", "comercio"), ("frutas", "comercio"), ("ropa", "comercio"), ("artesanias", "comercio"),
    ("frutas", "plaza_mercado"), ("ambulante", "venta_ambulante"),
    ("lavanderia", "servicios"), ("reparacion", "servicios"), ("taller", "servicios"),
)


def normalizar(texto: str | None) -> str:
    """Minúsculas y sin tildes, para comparar texto libre."""
    base = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(base.lower().split())


def entidades_de(oferente: str | None) -> list[str]:
    """Claves de ENTIDADES que nombra el oferente, en el orden del catálogo."""
    o = normalizar(oferente)
    return [clave for clave, (_, patron) in ENTIDADES.items() if re.search(patron, o)]


def lista(valor: str | None) -> list[str]:
    """Las columnas de varias opciones van separadas por |."""
    return [v for v in str(valor or "").split("|") if v]


def sectores_de(actividad: str | None) -> set[str]:
    """Sectores que sugiere la actividad declarada; vacío si no se reconoce."""
    a = normalizar(actividad)
    # Palabra completa, con plural opcional: "venta" o "ventas", nunca "inventario" ni "ventanas".
    return {sector for palabra, sector in _PALABRAS_SECTOR if re.search(rf"\b{re.escape(palabra)}(s|es)?\b", a)}


def ciudad(nombre: str | None) -> tuple[str, str, str] | None:
    """(municipio, departamento, nombre del departamento) de una ciudad de operación, o None."""
    return CIUDADES.get(normalizar(nombre))


def cubre(oferta: Mapping[str, Any], nombre_ciudad: str) -> str | None:
    """El motivo territorial si el alcance cubre la ciudad, o None."""
    codigos = lista(oferta.get("alcance"))
    if "nacional" in codigos:
        return "Cubre todo el país"
    c = ciudad(nombre_ciudad)
    if c is None:
        return None
    municipio, departamento, nombre_departamento = c
    if municipio in codigos:
        return f"Cubre {nombre_ciudad}"
    if departamento in codigos:
        return f"Cubre {nombre_departamento}"
    return None


def cruzar(oferta: Mapping[str, Any], negocio: Mapping[str, Any]) -> dict[str, Any] | None:
    """Cruza una oferta con un negocio. Devuelve None si una regla la excluye.

    `negocio` trae `ciudad` y `actividad`; nunca nombre, documento ni teléfono. El resultado es
    {oferta_codigo, motivos, por_confirmar}: motivos son reglas cumplidas, por_confirmar lo que
    la entidad debe revisar con la persona antes de avisar.
    """
    if oferta.get("estado") != "publicada" or oferta.get("anulado_en") is not None:
        return None
    territorio = cubre(oferta, str(negocio.get("ciudad") or ""))
    if territorio is None:
        return None
    motivos = [territorio]
    por_confirmar: list[str] = []

    sectores_oferta = set(lista(oferta.get("sectores")))
    sectores_negocio = sectores_de(negocio.get("actividad"))
    if "todos" in sectores_oferta:
        motivos.append("Abierta a todos los sectores")
    elif sectores_negocio & sectores_oferta:
        nombres = sorted(ETIQUETAS_SECTOR.get(s, s) for s in sectores_negocio & sectores_oferta)
        motivos.append(f"Es para {', '.join(nombres)}, la actividad del negocio")
    elif not sectores_negocio:
        nombres = sorted(ETIQUETAS_SECTOR.get(s, s) for s in sectores_oferta)
        por_confirmar.append(f"Es solo para {', '.join(nombres)}: confirmar la actividad")
    else:
        return None

    if oferta.get("vinculo_sismo") == "si":
        motivos.append("Responde al sismo")
    formalidad = oferta.get("formalidad_minima")
    if formalidad == "sin_registro":
        motivos.append("No exige registro mercantil")
    elif formalidad == "rut":
        por_confirmar.append("Pide RUT")
    elif formalidad == "registro_mercantil":
        por_confirmar.append("Pide matrícula mercantil vigente")
    elif formalidad == "formal_con_empleados":
        por_confirmar.append("Pide empresa formal con empleados")
    if oferta.get("requiere_rud") == "si":
        por_confirmar.append("Pide certificado de afectación por el sismo")
    poblaciones = lista(oferta.get("poblaciones"))
    if poblaciones:
        texto_poblaciones = ", ".join(ETIQUETAS_POBLACION.get(p, p.replace("_", " ")) for p in poblaciones)
        por_confirmar.append(f"Es para {texto_poblaciones}")
    if oferta.get("verificacion") != "verificada":
        por_confirmar.append("Condiciones por verificar con la entidad")
    return {"oferta_codigo": oferta["codigo"], "motivos": motivos, "por_confirmar": por_confirmar}


def orden(resultado: Mapping[str, Any], oferta: Mapping[str, Any]) -> tuple[int, int, int, str]:
    """Primero lo que menos hay que confirmar, lo verificado y lo ligado al sismo."""
    return (
        len(resultado["por_confirmar"]),
        0 if oferta.get("verificacion") == "verificada" else 1,
        0 if oferta.get("vinculo_sismo") == "si" else 1,
        str(oferta["codigo"]),
    )
