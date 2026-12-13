"""Exporta la malla de zonas a un GeoJSON por ciudad en frontend/src/zonas/ (issue #20, CA-13 y CA-24).

Cada zona lleva una sola propiedad, su identificador (`zona_codigo`), y las coordenadas a 6
decimales. El observatorio importa el archivo con `?url`: Vite le pone el hash del contenido en
el nombre y Cloudflare Pages lo sirve con caché inmutable. `version.json` guarda la versión que
declara el corte público (`observatorio/geometria.py`, la misma función).

Lee la malla de la semilla versionada (`src/app/datos_simulados/zonas.json`), la misma con que
se carga PostgreSQL. Uso, desde la raíz del repositorio:  python scripts/exportar_zonas.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

DESTINO = RAIZ / "frontend" / "src" / "zonas"


def main() -> None:
    from app.modulos.observatorio import geometria
    from app.nucleo.datos.semilla import leer_semilla

    zonas = leer_semilla()["zona"]
    DESTINO.mkdir(parents=True, exist_ok=True)
    for nombre, texto in geometria.textos(zonas).items():
        (DESTINO / nombre).write_text(texto, encoding="utf-8")
        print(f"{nombre}: {texto.count('zona_codigo')} zonas")
    (DESTINO / "version.json").write_text(json.dumps({"version": geometria.version(zonas)}) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
