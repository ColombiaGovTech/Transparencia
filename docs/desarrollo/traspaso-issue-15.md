# Traspaso del issue #15 · importación CSV/XLSX (PR-B en adelante)

> Documento de trabajo para quien continúe el #15. Solo planes y estado; sin código ni datos reales.

## Estado al 2026-12-12

- **PR-A fusionado** en `main` (#44, `a52e06c`): lectura CSV/XLSX con límites y anti zip-bomb, mapeo por reglas, normalización, máscara de datos personales, validación y solicitud segura al modelo. Vive en `src/app/modulos/ingesta/` y `src/tests/test_ingesta_*.py`.
- El issue #15 **sigue abierto** (Board: In Progress). Los PR siguientes usan `Refs #15`; solo el último usa `Closes #15`.
- Desbloqueado para **PR-B** (trabajador en partes, límite de costo, reanudación): #22 (CI/CD de la API) está cerrado. #10 (PostgreSQL) está cerrado, pero en el tablero figura en Ready to Test y falta confirmar que PostgreSQL está instalado en staging; PR-B no lo necesita, porque corre contra el backend JSON. El modelo va detrás de la interfaz `ModeloDeExtraccion` con un doble de prueba.
- Sigue bloqueado: llamada real al modelo (#11), pantalla de carga (#14), asignación de zona (#20) y **PR-C** (persistencia).
- Antes de PR-C: confirmar B1 (ver sección 1 del plan) y pedir al carril 1, por el issue 03, las tablas `importacion`, `fila_origen`, `parte_importacion` y el permiso `importar`.
- Por verificar: el catálogo de tipos de apoyo en `mapeo.py` es una suposición; contrastarlo con `docs/` y el issue 03.

## Reglas para quien continúe

- Una rama por issue desde `main` actualizado; PR pequeños; sin push directo a `main`.
- Solo tocar `src/app/modulos/ingesta/` y sus pruebas; nada de otros carriles.
- Ningún modelo recibe documento, nombre ni teléfono; nada se borra; solo datos ficticios; ningún secreto.
- Pruebas en verde (incluidas fronteras entre módulos) y `gitleaks` limpio antes del PR.

El plan siguiente es el simplificado del PR-A (ya implementado); su sección de PR-B/PR-C es la guía de lo que falta.

---

# Plan simplificado del issue #15 · importación CSV/XLSX con mapeo asistido

Base: issue #15, AGENTS.md y `main` (a8f24ef). Solo plan; no se escribió código ni se tocó el board.
Alcance de esta versión: **PR-A completo y verificable**; PR-B y PR-C quedan como una sola interfaz mínima y una lista corta, sin tareas detalladas.

## 0. Reglas de cero conflicto

- Solo se crean archivos en `src/app/modulos/ingesta/` y `src/tests/test_ingesta_*.py`. No se edita `nucleo/`, `identidad/`, `frontend/`, `requirements.txt`, `appsettings.json` ni `contrato.py`.
- PR-A no cambia `contrato.py` (los dos stubs siguen igual): la función nueva vive en `ingesta/analisis.py`. Así no hay "cambio de contrato" que pedir (regla 1).
- Los límites son constantes en `limites.py` (no `appsettings.json`): no toca configuración de carril 1. Se pasan a configuración en PR-C.
- Imports permitidos desde `ingesta`: solo `nucleo.seudonimo` (`normalizar_telefono`) y la biblioteca estándar. PR-A no usa repositorio ni base: es lectura, mapeo y validación puros, así corre igual con `datos.backend=json` o `postgres`.
- **Pedir via issue 03 (no se hace aquí):** tablas `importacion`, `fila_origen`, `parte_importacion`, con sus ediciones en `esquema.py`, políticas, semilla y `test_esquema.py` (hoy exige exactamente 10 tablas). También el permiso "importar" (vía `contrato` de identidad, #12) y el catálogo compartido de tipos de apoyo si carril 1 prefiere tenerlo en `nucleo`.

## 1. Los tres bloqueantes, resueltos

- **B1 · CA-7 vs CA-5/CL-7.** La fila de origen se guarda **sin documento ni teléfono ni correo en claro**: esas celdas se reemplazan por el marcador `«dato protegido»` antes de guardar. El teléfono real ya vive cifrado en `registro_ayuda.contacto_cifrado` y el documento solo como `seudonimo_documento`, así que **no hace falta la tabla ni el cifrado extra por celda** del plan anterior. Se enmascaran también las columnas no mapeadas cuya forma parezca documento o teléfono (8–11 dígitos, o `+57…`). El archivo original no se conserva en este corte (solo checksum, nombre, hoja y tamaño). PR-A implementa y prueba la función pura `enmascarar_fila`; el guardado es PR-C. Se aclara CA-5 con un comentario en el issue: "fila original sin datos personales en claro". Necesita visto bueno del coordinador **antes de PR-C**, no antes de PR-A.
- **B2 · sin encabezado.** Si más de la mitad de las celdas de la primera fila tienen forma de dato (solo dígitos, fecha o teléfono), `analizar_archivo` devuelve `estado = "requiere_confirmacion_de_encabezado"` con encabezados `columna_1..n`; no adivina. Con `primera_fila_es_encabezado=True/False` explícito, sigue. Sin confirmar no hay nada guardable (CA-4). Una sola fila sin datos: "El archivo no tiene filas para importar." (CL-2).
- **B3 · origen del catálogo.** Solo el **catálogo de TRAZA** (ciudades Cali, Pereira, Manizales y tipos de apoyo) puede ir al modelo; los valores distintos del archivo **nunca** salen del servidor. Cruce local por minúsculas, sin tildes y sin espacios, más `difflib` de la biblioteca estándar. Lo dudoso queda "por revisar"; lo que no empareja queda "sin clasificar", sin inventar. Los tipos de apoyo viven como constante en `mapeo.py` (hay que revisar si `docs/` ya define la lista; si sí, copiar sus valores exactos).

## 2. Archivos de PR-A (8 de código, 4 de pruebas; antes ~20 y ~12)

```
src/app/modulos/ingesta/limites.py              # constantes y errores de límites
src/app/modulos/ingesta/lector_csv.py
src/app/modulos/ingesta/lector_xlsx.py
src/app/modulos/ingesta/formas.py               # forma de celda y heurística de encabezado
src/app/modulos/ingesta/mapeo.py                # campos destino, catálogo, mapeador por reglas, propuesta
src/app/modulos/ingesta/normalizacion.py        # fecha, teléfono, ciudad, tipo, nombre y enmascarar_fila
src/app/modulos/ingesta/validacion.py           # informe de calidad y certeza
src/app/modulos/ingesta/solicitud_al_modelo.py  # frontera con la IA (solo texto seguro)
src/app/modulos/ingesta/analisis.py             # une todo: analizar_archivo(...)
src/tests/test_ingesta_lectura.py
src/tests/test_ingesta_mapeo.py
src/tests/test_ingesta_normalizacion_validacion.py
src/tests/test_ingesta_frontera_ia.py
```

(`analisis.py` hace nueve de código; sigue siendo menos de la mitad del plan anterior.) El PR #44 añadió además `tabla.py` (resultado común de los dos lectores). En `main` ya estaban, desde el esqueleto del núcleo (#27), `rutas.py` (lectura de `registro_ayuda`), `contrato.py` y `migraciones/0001_registro_ayuda.sql`. Sin `__init__.py` nuevos de subpaquetes: todo queda plano en el paquete existente. Sin interfaces en PR-A: hay una sola implementación de cada pieza, y la regla es abstraer a partir de 2 usos.

Estilo en todos los archivos: comentarios en inglés, una línea, numerados por función, comentario de cabecera de una línea sobre cada función/clase, divisores `# --- CONSTANTS ---`, `# --- MODELS ---`, `# --- HELPERS ---`, luego lo principal. Sin secciones en archivos pequeños de una sola cosa.

## 3. Tareas de PR-A

| Tarea | Archivos | Hecho cuando |
|---|---|---|
| **T1** Límites y lector CSV: 10 MiB (medido antes de leer), `.csv`/`.xlsx`, 50 000 filas, 100 columnas, celda de 2 000 caracteres, UTF-8 con BOM y luego Latin-1, coma o punto y coma | `limites.py`, `lector_csv.py`, `test_ingesta_lectura.py` | Pruebas: 10 MiB exactos pasa y +1 byte da "El archivo supera el tamaño máximo de 10 MiB." (CA-19); `.pdf`/`.xls` da "Solo se admiten archivos .csv y .xlsx." (CL-1); vacío o solo encabezados da CL-2; tildes y eñes intactas con ambos separadores (CL-3). |
| **T2** Lector XLSX con `zipfile` + `xml.etree` (`iterparse`, sin DTD): firma `PK\x03\x04`, tope descomprimido 100 MiB, razón 100:1, ≤ 200 entradas, sin `vbaProject.bin` ni `externalLinks/`, valor en caché de `<v>`, hojas listadas y una sola elegida | `lector_xlsx.py`, mismo archivo de pruebas | XLSX ficticio generado en el test: zip-bomb sintético rechazado; `.xlsm` y DTD rechazados; varias hojas sin elegir devuelven la lista (CL-4); fórmula sin valor en caché queda vacía y la fila por revisar (CL-5); mismo contenido en CSV y XLSX da las mismas filas (CA-1). |
| **T3** Inyección de fórmulas: celdas que empiezan por `=`, `+`, `-`, `@` se leen siempre como texto | `lector_xlsx.py`, `lector_csv.py`, prueba en `test_ingesta_lectura.py` | `=HYPERLINK("http://evil.example","x")` y `=cmd\|' /C calc'!A0` llegan como texto literal, nada se evalúa, y `solicitud_al_modelo` solo los muestra como forma (`=Aaaa…`). |
| **T4** `formas.py`: `forma_de_celda` y `parece_encabezado` | `formas.py`, `test_ingesta_frontera_ia.py` | `"3105551234"` da `"9999999999"`, `"Ana"` da `"Aaa"`; primera fila de datos dispara B2. |
| **T5** `mapeo.py`: `CampoDestino` (dataclass), catálogo (B3), mapeador por reglas (sinónimos de encabezado más forma), `PropuestaDeMapeo` con columna sin certeza = sin mapear | `mapeo.py`, `test_ingesta_mapeo.py` | CSV y XLSX con nombres distintos de columna dan el mismo mapeo (CA-1); mapeo editado reemplaza al propuesto (CA-2); columna sin certeza llega sin mapear; dos columnas al mismo campo exigen resolver (CL-8); columna sin campo se conserva (CL-7); sin llave de IA, el recorrido completo funciona solo con reglas (CA-11). Coherencia de los campos con `ESQUEMA["registro_ayuda"]` (solo lectura). |
| **T6** `normalizacion.py`: fechas DD/MM/AAAA e ISO, teléfono con `normalizar_telefono`, ciudad y tipo contra catálogo, nombre (espacios y mayúsculas), `enmascarar_fila` (B1) | `normalizacion.py`, `test_ingesta_normalizacion_validacion.py` | Formatos mezclados dan un único formato y el original sigue en la fila (CA-8); `31/02/2026` y texto no fecha van a por revisar (CL-6); `03/04/2026` es 3 de abril; fila sin teléfono ni dirección queda vacía, sin completar (CA-6); documento `1234567890` ficticio no aparece en la salida de `enmascarar_fila` (CA-7). |
| **T7** `validacion.py`: filas por revisar con motivo (sin ciudad o sin tipo, CA-3), duplicados idénticos (CL-9), certeza 0..1 con tope 0,90 y sin valor por defecto (CL-12, CL-14), conteos listas/por revisar/excluidas | `validacion.py`, mismo archivo de pruebas | Las filas por revisar se cuentan aparte y no son "guardables" hasta corregirse o excluirse; certeza ausente o fuera de rango se rechaza. |
| **T8** `solicitud_al_modelo.py`: texto con encabezados, catálogo y formas, nada más | `solicitud_al_modelo.py`, `test_ingesta_frontera_ia.py` | Archivo lleno de documentos, nombres y teléfonos ficticios: ninguno aparece en el texto (CA-10, regla 5). No hace ninguna llamada de red. |
| **T9** `analisis.py`: `analizar_archivo(nombre, contenido, hoja=None, primera_fila_es_encabezado=None)` devuelve estado, hojas, mapeo propuesto, informe y filas normalizadas; **no guarda nada** | `analisis.py`, prueba de extremo a extremo en `test_ingesta_mapeo.py` | CSV y XLSX equivalentes dan los mismos registros (CA-1); ningún camino escribe en repositorio (CA-4). |

Cierre de PR-A: `pytest` completo en verde (incluido `test_fronteras.py`, que no debe cambiar), `gitleaks` limpio, datos ficticios rotulados, `Refs #15` (no `Closes`).

## 4. PR-B y PR-C: una interfaz y una lista

**PR-B (modelo, costo y reanudación) queda detrás de una sola interfaz**, definida cuando haya el segundo uso real (el mapeador con modelo):

```python
class ModeloDeExtraccion(Protocol):
    # Proposes a column mapping from the safe request text only.
    def proponer_mapeo(self, solicitud: str) -> PropuestaDeMapeo | None: ...
```

El mapeador por reglas es el respaldo siempre. Sin llave devuelve `None` (ADR 0003, CA-11). Pendientes: aviso proveedor/país (CA-18), tope de costo con pausa (CA-14), reintento con aviso parcial (CL-10). Se hacen cuando #11 (llave y TLS) lo permita.

**PR-C (persistencia, trabajador, zona, puntaje)**, pendiente de #22, #11, #20, #14, #12 y de la petición por issue 03: tablas y migración con RLS, guardado de fila enmascarada (B1), registros con seudónimo, zona por resolutor inyectado, confirmación/descarte por anulación, auditoría y evento `ImportacionGuardada`, reanudación idempotente (CA-13), y un solo `Closes #15` en el último PR.

## 5. Qué se recortó y por qué es seguro

1. **Subpaquetes `lectura/`, `mapeo/`, `normalizacion/`, `validacion/`, `trabajos/`, `persistencia/` (~20 archivos) → 9 archivos planos.** Seguro: es reorganización; cada archivo conserva una sola razón de cambio y las pruebas son las mismas.
2. **Todos los `Protocol` de PR-A (`LectorDeArchivo`, `MapeadorDeColumnas`, `ProcesadorDeTrabajos`, `ResolutorDeZona`, `CatalogoDeValores`, registro de mapeadores).** Seguro: cada uno tiene una sola implementación hoy; se introducen con el segundo uso (PR-B/PR-C) sin romper nada, porque PR-A no los expone.
3. **T0 como tarea previa.** Seguro: B2 y B3 quedan decididos y probados dentro de PR-A; solo B1 necesita confirmación y solo bloquea PR-C.
4. **Normalizador de montos (T8 anterior).** Seguro: ningún CA/CL lo pide y `monto_cop` es opcional; entra en PR-C con el guardado.
5. **Sobrante de PR-B (T12 presupuesto, T13 reanudación, T14 inline/trabajo, hash de caché, huella de configuración).** Seguro: dependen de #22 y #11, que no están; CA-12 a CA-14 no se cierran hasta PR-C y se dicen pendientes.
6. **Tablas `fila_origen` y cifrado por celda (B1 anterior).** Seguro: enmascarar documento, teléfono y correo da el mismo cumplimiento de CA-7 sin tabla ni llave extra; el teléfono ya vive cifrado en `contacto_cifrado`.
7. **Límites en `appsettings.json` y cambios a `contrato.py`.** Seguro: constantes locales y archivo nuevo evitan editar archivos de carril 1; moverlos a configuración en PR-C es mecánico.
8. **Petición a carril 1 (T16) pasa a "pedir via issue 03" sin ejecutar.** Seguro: PR-A no la necesita y no hay riesgo de conflicto con `test_esquema.py`.

## 6. Riesgos que quedan

- Los tipos de apoyo del catálogo deben coincidir con los de `docs/`; si difieren, se corrigen en `mapeo.py` y se avisa en el issue 03.
- Sin `openpyxl`, el XLSX propio solo lee lo básico (celdas, cadenas compartidas, fechas por número de serie). Si hace falta más, es un PR de dependencia aparte.
- CA-5 solo queda cerrado con la aclaración de B1 en el issue.
