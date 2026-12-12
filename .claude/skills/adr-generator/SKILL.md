---
name: adr-generator
description: >-
  Redacta, numera y registra Architecture Decision Records (ADRs) en
  docs/adr/ siguiendo la plantilla del proyecto, con aprobación obligatoria
  previa y actualización automática del índice docs/adr/README.md. Úsala cuando
  el usuario pida documentar una decisión técnica o arquitectónica, crear un
  ADR o reemplazar uno existente.
---

# ADR Generator

Documenta decisiones técnicas y arquitectónicas relevantes en `docs/adr/` como memoria permanente del proyecto.

## Reglas innegociables

1. **No escribas archivos sin aprobación explícita.** Muestra primero el borrador completo del ADR y espera confirmación del usuario antes de crear o modificar archivos en `docs/adr/`.
2. **Inmutabilidad de ADRs aceptados.** Nunca reescribas la decisión de un ADR `Aceptado`. Si una decisión cambia, crea un nuevo ADR y actualiza **únicamente** la línea `Estado` del ADR anterior a `Reemplazado por [ADR-XXXX](./XXXX-slug.md)` (y su fila en `docs/adr/README.md`).
3. **Usa siempre la plantilla oficial:** [docs/adr/template.md](../../../docs/adr/template.md).
4. **Conciso y objetivo:** un ADR debe poder leerse en 2 minutos; evita relleno y deja claros los *trade-offs* y alternativas descartadas.

## Flujo de trabajo

### 1. Revisar el estado actual de `docs/adr/`

1. Lista los archivos existentes en `docs/adr/` para:
   - Detectar si ya existe un ADR relacionado o uno que deba marcarse como `Reemplazado`.
   - Determinar el siguiente número secuencial de 4 dígitos (`0001`, `0002`, ...).
2. Lee [docs/adr/template.md](../../../docs/adr/template.md) y [docs/adr/README.md](../../../docs/adr/README.md).

### 2. Clarificar si falta información

Si el usuario no especificó alguno de estos puntos clave, haz preguntas breves (máximo 4):
- Qué problema o restricción motiva la decisión.
- Qué alternativas se descartaron y por qué.
- Si reemplaza un ADR previo.
- Qué número de Issue o PR está asociado (`#<num>`), si existe.

### 3. Redactar borrador y pedir aprobación (STOP obligatorio)

Presenta al usuario:
1. El nombre de archivo propuesto: `docs/adr/<XXXX>-<slug-corto>.md`.
2. El contenido completo del ADR siguiendo `docs/adr/template.md` (con la fecha actual y estado `Propuesto` o `Aceptado` según indique el usuario).
3. Si reemplaza un ADR anterior, indica qué ADR se actualizará a `Reemplazado por ADR-XXXX`.

Pregunta explícitamente: *"¿Apruebas este ADR para crearlo en `docs/adr/` y actualizar el índice?"*

**Detente aquí** hasta recibir aprobación explícita.

### 4. Registrar el ADR (solo tras aprobación)

1. Crea el archivo `docs/adr/<XXXX>-<slug-corto>.md`.
2. Actualiza la tabla en `docs/adr/README.md` agregando la fila del nuevo ADR (eliminando la fila placeholder si era el primero).
3. Si reemplaza un ADR anterior, actualiza únicamente el campo **Estado** del ADR anterior y su fila correspondiente en `docs/adr/README.md`.
4. Confirma las rutas creadas/actualizadas y recuerda incluir el ADR en el PR vinculado al issue correspondiente.
