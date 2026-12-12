---
name: spec-generator
description: >-
  Crea especificaciones funcionales listas para publicarse como GitHub Issues
  (1 spec = 1 issue) con criterios de aceptación definidos, testeables y
  verificables, aprobación obligatoria previa y flujo de 1 rama por issue.
  Úsala cuando el usuario pida crear una spec, especificar una funcionalidad,
  redactar requisitos o preparar un issue antes de programar.
---

# Spec Generator (GitHub Issue-Driven)

Guía al usuario para definir una especificación clara antes de escribir código y publicarla como un **GitHub Issue** una vez aprobada.

## Reglas innegociables

1. **No escribas ni modifiques código.** Esta skill define únicamente el **QUÉ** y el **POR QUÉ**, nunca detalles internos de implementación salvo restricciones explícitas del proyecto.
2. **1 spec = 1 GitHub Issue.** El issue en GitHub es la única fuente de verdad; no dupliques la spec en archivos locales del repositorio.
3. **Aprobación obligatoria antes de publicar.** Nunca ejecutes `gh issue create` sin aprobación explícita del usuario sobre el borrador final.
4. **Criterios de aceptación verificables y testeables.** Todo criterio debe poder probarse de forma objetiva (pasa / no pasa). Evita términos vagos como "rápido", "bonito", "fácil" o "intuitivo".
5. **1 rama por issue.** Ninguna implementación debe hacerse directamente sobre `main`.

## Flujo de trabajo

### 1. Contexto mínimo

Lee `AGENTS.md`, `CONTRIBUTING.md` y `README.md` si existen y tienen contenido, solo para alinear terminología, alcance y convenciones del proyecto.

### 2. Clarificación de ambigüedades

Si la idea inicial tiene vacíos relevantes, haz preguntas concretas y breves (máximo 5 en total) cubriendo:
- Quién usa la funcionalidad y qué problema resuelve.
- Comportamiento esperado ante errores o datos vacíos/inválidos.
- Qué queda explícitamente fuera de alcance.

Si la idea ya está suficientemente clara, pasa directo al borrador.

### 3. Redacción del borrador

Redacta la spec siguiendo exactamente la estructura de [spec-template.md](./spec-template.md):

- **Título propuesto:** conciso y orientado al resultado (ej. `feat: filtrar contratos por año y entidad`).
- **Tipo / etiquetas sugeridas:** `feat`, `fix`, `chore`, `docs` o `refactor`.
- **Criterios de aceptación (`CA-1`, `CA-2`, ...):** redactados como checkboxes `- [ ]` en formato **Dado / Cuando / Entonces** o **Cuando `<evento>`, el sistema debe `<resultado observable>`**.
- **Casos límite:** entradas vacías, errores de red, duplicados, permisos o estados intermedios relevantes.
- **Fuera de alcance:** qué NO incluye este issue para evitar crecimiento descontrolado (*scope creep*).
- **Dudas abiertas:** marca cualquier punto sin definir con `[NECESITA ACLARACIÓN]`.

### 4. Compuerta de aprobación (STOP obligatorio)

Muestra al usuario:
1. El título propuesto y las etiquetas sugeridas.
2. El cuerpo completo del issue en Markdown.

Luego pregunta explícitamente si aprueba crear el issue en GitHub o si quiere ajustar algo.

**Detente aquí.** No ejecutes comandos de `gh` ni de `git` hasta recibir aprobación explícita y resolver cualquier `[NECESITA ACLARACIÓN]`.

### 5. Publicación en GitHub Issues (solo tras aprobación)

1. Verifica si GitHub CLI está autenticado ejecutando `gh auth status`.
2. Si está autenticado, crea el issue pasando el cuerpo vía `--body-file` (o entrada estándar) para evitar errores de escape en terminal:
   ```bash
   gh issue create --title "<título>" --body-file <archivo-temporal>
   ```
   *(Agrega `--label` solo si la etiqueta ya existe en el repositorio; elimina el archivo temporal al terminar).*
3. Informa al usuario el número (`#<num>`) y la URL del issue creado.
4. **Fallback:** si `gh` no está instalado o no tiene sesión activa, entrega el título y el cuerpo en un bloque Markdown listos para copiar y pegar manualmente en GitHub.

### 6. Rama por issue

Con el `#<num>` del issue creado, propón el nombre de rama siguiendo la convención de `CONTRIBUTING.md`:

```text
<nombre><inicial_primer_apellido><inicial_segundo_apellido>/<descripcion-corta>
```

Ejemplo: `santiagojs/pipelines`.

Pregunta al usuario si desea empezar a implementar este issue ahora:
- **Si confirma que sí:** verifica que el working tree no tenga cambios conflictivos, asegúrate de partir de `main` actualizado y crea la rama (`git checkout -b <prefijo>/<descripcion-corta>`).
- **Si solo está creando backlog:** no cambies de rama; deja el comando listo para cuando inicie el desarrollo.

Recuerda siempre que, al abrir el Pull Request, deberá vincularse al issue en la sección **Development** de GitHub (por ejemplo agregando `Closes #<num>` en la descripción del PR, según `CONTRIBUTING.md`).
