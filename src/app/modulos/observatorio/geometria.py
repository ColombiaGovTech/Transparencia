"""Geometría pública de las zonas: un GeoJSON por ciudad y su versión (issue #20, CA-13 a CA-15).

Una sola implementación para el script que escribe `frontend/src/zonas/` y para el corte, que
declara la versión de la geometría a la que corresponden sus cifras: así el navegador no une
cifras con una geometría de otra versión (CL-7). Cada zona lleva solo su identificador y las
coordenadas van a 6 decimales.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from typing import Any


def _redondear(coordenadas: Any) -> Any:
    if isinstance(coordenadas, (int, float)):
        return round(float(coordenadas), 6)
    return [_redondear(c) for c in coordenadas]


def nombre_de_ciudad(ciudad: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", ciudad) if unicodedata.category(c) != "Mn")
    return sin_tildes.lower().replace(" ", "-")


def colecciones(zonas: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """{ciudad: FeatureCollection}, con las zonas vigentes en orden de código."""
    por_ciudad: dict[str, list[dict[str, Any]]] = {}
    for z in sorted(zonas, key=lambda z: z["codigo"]):
        if z.get("anulado_en"):
            continue
        geom = z["geom"] if isinstance(z["geom"], dict) else json.loads(z["geom"])
        por_ciudad.setdefault(z["ciudad"], []).append({
            "type": "Feature",
            "properties": {"zona_codigo": z["codigo"]},
            "geometry": {"type": geom["type"], "coordinates": _redondear(geom["coordinates"])},
        })
    return {c: {"type": "FeatureCollection", "features": f} for c, f in sorted(por_ciudad.items())}


def textos(zonas: list[dict[str, Any]]) -> dict[str, str]:
    """{nombre de archivo: contenido} tal como se versionan en frontend/src/zonas/."""
    return {
        f"{nombre_de_ciudad(c)}.geojson": json.dumps(col, ensure_ascii=False, separators=(",", ":")) + "\n"
        for c, col in colecciones(zonas).items()
    }


def version(zonas: list[dict[str, Any]]) -> str:
    """Hash corto del contenido de los archivos de todas las ciudades, en orden."""
    return hashlib.sha256("".join(textos(zonas).values()).encode("utf-8")).hexdigest()[:12]
