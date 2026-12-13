"""Los módulos de TRAZA y el orden en que se aplican sus migraciones.

Es la única lista de módulos del proyecto. Las migraciones de cada uno viven en
`app/modulos/<nombre>/migraciones/` y se aplican después de las del núcleo
(`src/db/migraciones/`), en este orden.
"""

MODULOS: tuple[str, ...] = (
    "identidad",
    "registro",
    "conversacion",
    "ingesta",
    "conciliacion",
    "puntaje",
    "entregas",
    "auditoria",
    "observatorio",
    "oferta",
    "asistente",
)
