# ADR-0022: openpyxl pasa a las dependencias de desarrollo

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #128 (CA-8)

## Contexto

El [ADR 0001](./0001-topologia-y-lenguaje-de-la-api.md) eligió openpyxl para leer XLSX. La ingesta que quedó en `main` no lo usa: `src/app/modulos/ingesta/lector_xlsx.py` lee el archivo con `zipfile` y `xml.etree` de la biblioteca estándar, rechaza macros, vínculos externos y cualquier XML con `<!DOCTYPE` o `<!ENTITY` (`MARCAS_DE_DTD`), y pone topes al tamaño descomprimido, a la razón de compresión, a las filas y a las columnas. El rechazo de DTD y entidades es lo que lo protege de la expansión de XML sin defusedxml.

A la fecha de este ADR, openpyxl aparece en tres lugares del código y las dependencias:

| Lugar | Uso |
|---|---|
| `src/requirements.txt` | `openpyxl==3.1.5` y su dependencia `et-xmlfile==2.0.0`, que se instalan en staging y production |
| `src/app/modulos/ingesta/_archivos.py` | Lectura de XLSX del lector simulado. El propio archivo dice que nada lo importa desde el PR-C del #15 |
| `scripts/generar_datos_simulados.py` | Escribe el XLSX ficticio de `datos_simulados/archivos/`, que se corre a mano con `make datos-simulados` |

Ninguna prueba ni ningún flujo de la CI importa openpyxl. El despliegue (`cd-api.yml`) ya instala solo `requirements.txt` en el entorno del servidor y comprueba que `from app.main import app` carga. Además, `docs/arquitectura/seguridad-y-privacidad.md` (fila "Archivos de entidades") dice que se instala defusedxml para proteger a openpyxl de la expansión de XML, y defusedxml no está en `requirements.txt`: solo llega al entorno de desarrollo como dependencia indirecta de pip-audit.

## Decisión

Se propone:

1. Sacar `openpyxl` y `et-xmlfile` de `src/requirements.txt` y fijarlos en `src/requirements-dev.txt`, que ya incluye `requirements.txt` con `-r`. Así el generador de datos ficticios sigue funcionando en desarrollo y la API de staging y production no instala un lector de XLSX que no usa.
2. Dejar `_archivos.py` donde está, porque nada se borra. Si alguien lo vuelve a importar sin openpyxl instalado, ya responde con `ValorInvalido("Falta openpyxl para leer XLSX.")` y no falla al arrancar.
3. Corregir la fila "Archivos de entidades" de `seguridad-y-privacidad.md` para que describa el lector propio, su rechazo de DTD y entidades y sus topes, sin defusedxml. Revisar también las menciones de openpyxl en `docs/desarrollo/contratos.md`, `docs/desarrollo/traspaso-issue-15.md` y `docs/arquitectura/vista-general.md`.
4. No reescribir el ADR 0001, que está aceptado: cambiar su estado a "Aceptado, reemplazado en parte por 0012 y 0022" y ajustar la tabla de licencias de `docs/arquitectura/vista-general.md`, porque la lectura de XLSX la hace la biblioteca estándar.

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
- La CI corre `pip-audit -r src/requirements.txt` (`ci-api.yml`): openpyxl sale del alcance de esa auditoría. Es coherente con que no corra en el servidor.

### Riesgos o acciones de seguimiento
- Antes de mover la dependencia, confirmar con `grep -rn openpyxl src/app` que solo aparece en `_archivos.py` y que `python -c "import app.main"` arranca en un entorno instalado solo con `requirements.txt`; el paso de `cd-api.yml` lo repite en cada despliegue.
- Actualizar el comentario `# pragma: no cover - openpyxl está en requirements.txt` de `_archivos.py`.
