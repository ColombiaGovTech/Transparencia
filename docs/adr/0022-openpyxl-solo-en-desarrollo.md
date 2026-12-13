# ADR-0022: openpyxl pasa a las dependencias de desarrollo

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #128 (CA-8)

## Contexto

El [ADR 0001](./0001-topologia-y-lenguaje-de-la-api.md) eligió openpyxl para leer XLSX. La ingesta que quedó en `main` no lo usa: `src/app/modulos/ingesta/lector_xlsx.py` lee el archivo con `zipfile` y `xml.etree` de la biblioteca estándar, rechaza macros y vínculos externos y pone topes al tamaño descomprimido, a la razón de compresión, a las filas y a las columnas.

A la fecha de este ADR, openpyxl aparece en tres lugares:

| Lugar | Uso |
|---|---|
| `src/requirements.txt` | `openpyxl==3.1.5` y su dependencia `et-xmlfile==2.0.0`, que se instalan en staging y production |
| `src/app/modulos/ingesta/_archivos.py` | Lectura de XLSX del lector simulado. El propio archivo dice que nada lo importa desde el PR-C del #15 |
| `scripts/generar_datos_simulados.py` | Escribe el XLSX ficticio de `datos_simulados/archivos/`, que se corre a mano con `make datos-simulados` |

Ninguna prueba ni ningún flujo de la CI importa openpyxl. Además, `docs/arquitectura/seguridad-y-privacidad.md` (fila "Archivos de entidades") dice que se instala defusedxml para proteger a openpyxl de la expansión de XML, y defusedxml no está en `requirements.txt`.

## Decisión

Se propone:

1. Sacar `openpyxl` y `et-xmlfile` de `src/requirements.txt` y fijarlos en `src/requirements-dev.txt`, que ya incluye el primero con `-r`. Así el generador de datos ficticios sigue funcionando en desarrollo y la API de staging y production no instala un lector de XLSX que no usa.
2. Dejar `_archivos.py` donde está, porque nada se borra. Si alguien lo vuelve a importar sin openpyxl instalado, ya responde con `ValorInvalido("Falta openpyxl para leer XLSX.")` y no falla al arrancar.
3. Corregir la fila "Archivos de entidades" de `seguridad-y-privacidad.md` para que describa el lector propio y sus topes, sin defusedxml.
4. Actualizar el punto 5 del ADR 0001 y la tabla de licencias de `docs/arquitectura/vista-general.md`: la lectura de XLSX la hace la biblioteca estándar.

Este ADR no cambia ninguna dependencia por sí solo. Los cambios 1, 3 y 4 van en un PR aparte si se acepta.

## Alternativas consideradas

- **Dejar openpyxl en producción:** no rompe nada, pero instala en el servidor código de lectura de XML que nadie ejecuta y que, según su documentación, no se protege por defecto contra la expansión de entidades. Cada dependencia sin uso es superficie de ataque y un aviso más en `pip-audit`.
- **Quitar openpyxl del todo y reescribir el generador sin él:** obliga a escribir XLSX a mano en el script, con más código y el riesgo de cambiar los bytes del archivo ficticio que usan las pruebas. No aporta frente a tenerlo solo en desarrollo.
- **Volver a leer XLSX con openpyxl en la ingesta:** descartada; el lector propio ya trae los topes de tamaño, compresión y filas con sus pruebas, y openpyxl no los da.

## Consecuencias

### Positivas
- La imagen de la API instala dos paquetes menos y ningún lector de XML sin uso.
- La documentación de seguridad describe lo que de verdad corre.

### Negativas / Trade-offs
- Quien quiera regenerar los datos ficticios tiene que instalar `requirements-dev.txt`, que es lo que ya hace `make datos-simulados`.

### Riesgos o acciones de seguimiento
- Antes de mover la dependencia, confirmar con `grep -rn openpyxl src/app` que solo aparece en `_archivos.py` y que `python -c "import app.main"` arranca en un entorno instalado solo con `requirements.txt`.
