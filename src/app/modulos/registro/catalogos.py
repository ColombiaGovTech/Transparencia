"""Catálogos cerrados y aviso de tratamiento del módulo de registro (issue [05] #13).

Los puntos de referencia por barrio son DATOS FICTICIOS de prueba para el MVP:
sirven únicamente para asignar la zona (malla hexagonal del observatorio) cuando
el comerciante se registra sin JavaScript. No representan la ubicación exacta del
negocio y nunca se muestran a ningún actor.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


CIUDADES: tuple[str, ...] = ("Cali", "Pereira", "Manizales")

TIPOS_DOCUMENTO: tuple[tuple[str, str], ...] = (
    ("CC", "Cédula de ciudadanía (CC)"),
    ("CE", "Cédula de extranjería (CE)"),
    ("TI", "Tarjeta de identidad (TI)"),
    ("PA", "Pasaporte (PA)"),
    ("PPT", "Permiso por Protección Temporal (PPT)"),
)
CODIGOS_TIPO_DOCUMENTO: frozenset[str] = frozenset(c for c, _ in TIPOS_DOCUMENTO)

AFECTACIONES: tuple[tuple[str, str], ...] = (
    ("local_destruido", "Local destruido o inutilizable"),
    ("inventario_perdido", "Inventario perdido"),
    ("equipos_danados", "Equipos o herramientas dañados"),
    ("perdida_ingresos", "Pérdida de ingresos"),
)
AFECTACIONES_POR_CODIGO: dict[str, str] = dict(AFECTACIONES)

NECESIDADES: tuple[tuple[str, str], ...] = (
    ("reparacion_local", "Reparación del local"),
    ("inventario_materia_prima", "Inventario o materia prima"),
    ("equipos_herramientas", "Equipos o herramientas"),
    ("capital_trabajo", "Capital de trabajo"),
)
NECESIDADES_POR_CODIGO: dict[str, str] = dict(NECESIDADES)

AVISO_TRATAMIENTO_VERSION = "v1-mvp-ficticio"
AVISO_TRATAMIENTO_TEXTO = (
    "Aviso de tratamiento de datos (versión de prueba con datos ficticios — Ley 1581 de 2012): "
    "TRAZA usa la información que usted declara únicamente para coordinar y verificar entregas "
    "de apoyo tras el sismo en Cali, Pereira y Manizales. Su negocio podrá aparecer como candidato "
    "en las jornadas de las entidades que atienden su zona. Si declara su documento, se guarda solo "
    "como seudónimo; su teléfono se guarda cifrado y nunca se publica. El observatorio público solo "
    "muestra cifras agregadas por zona, sin datos personales."
)


@dataclass(frozen=True, slots=True)
class Barrio:
    codigo: str
    ciudad: str
    nombre: str
    # Punto GeoJSON FICTICIO de referencia del barrio (lon, lat) para asignar zona.
    lon: float
    lat: float

    @property
    def punto_geojson(self) -> dict[str, Any]:
        return {"type": "Point", "coordinates": [self.lon, self.lat]}


# Catálogo inicial de barrios por ciudad (puntos de referencia FICTICIOS del MVP).
# Los barrios de Cali caen dentro de las celdas CALI-001 a CALI-007 de zonas.json.
BARRIOS: tuple[Barrio, ...] = (
    # Cali
    Barrio("cali-san-pedro", "Cali", "San Pedro (Centro)", -76.531443, 3.451921),
    Barrio("cali-san-nicolas", "Cali", "San Nicolás", -76.523649, 3.451921),
    Barrio("cali-granada", "Cali", "Granada", -76.527546, 3.458671),
    Barrio("cali-san-antonio", "Cali", "San Antonio", -76.535340, 3.458671),
    Barrio("cali-san-cayetano", "Cali", "San Cayetano", -76.539237, 3.451921),
    Barrio("cali-san-bosco", "Cali", "San Bosco", -76.535340, 3.445171),
    Barrio("cali-sucre", "Cali", "Sucre", -76.527546, 3.445171),
    # Pereira
    Barrio("pereira-centro", "Pereira", "Centro", -75.696100, 4.813300),
    Barrio("pereira-cuba", "Pereira", "Cuba", -75.736400, 4.805800),
    Barrio("pereira-alamos", "Pereira", "Álamos", -75.684500, 4.805000),
    Barrio("pereira-villavicencio", "Pereira", "Villavicencio", -75.691000, 4.817000),
    # Manizales
    Barrio("manizales-centro", "Manizales", "Centro", -75.517400, 5.068900),
    Barrio("manizales-chipre", "Manizales", "Chipre", -75.526200, 5.070600),
    Barrio("manizales-el-cable", "Manizales", "El Cable", -75.489800, 5.056300),
    Barrio("manizales-palermo", "Manizales", "Palermo", -75.492200, 5.052500),
)

BARRIOS_POR_CODIGO: dict[str, Barrio] = {b.codigo: b for b in BARRIOS}
BARRIOS_POR_CIUDAD: dict[str, tuple[Barrio, ...]] = {
    ciudad: tuple(b for b in BARRIOS if b.ciudad == ciudad) for ciudad in CIUDADES
}


def obtener_barrio(ciudad: str, codigo_barrio: str) -> Barrio | None:
    """Devuelve el barrio si existe y pertenece a la ciudad indicada."""
    barrio = BARRIOS_POR_CODIGO.get(codigo_barrio)
    if barrio is None or barrio.ciudad != ciudad:
        return None
    return barrio
