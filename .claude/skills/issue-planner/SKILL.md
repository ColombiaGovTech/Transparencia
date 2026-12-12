---
name: issue-planner
description: >-
  Genera el plan técnico y la lista de tareas verificables (T1, T2, ...) para
  un GitHub Issue ya aprobado y lo publica como comentario en ese mismo issue
  tras aprobación explícita del usuario. Úsala cuando el usuario pida planificar
  un issue, definir el plan técnico o desglosar tareas antes de implementar.
---

# Issue Planner (Plan + Tareas en el GitHub Issue)

Toma un **GitHub Issue (spec)** ya aprobado y produce un **Plan técnico + Lista de tareas (`T1`, `T2`, ...)** antes de escribir código, manteniendo el Issue como única fuente de verdad (sin crear archivos `plan.md` o `tasks.md` locales).

## Reglas innegociables

1. **No escribas ni modifiques código.** Esta skill define únicamente el **CÓMO** técnico y el orden de ejecución.
2. **Respeta los ADRs vigentes.** Lee `docs/adr/` antes de proponer arquitectura, librerías o cambios estructurales. Nunca contradigas un ADR `Aceptado` sin advertirlo explícitamente y proponer un nuevo ADR.
3. **Aprobación obligatoria antes de publicar.** Nunca ejecutes `gh issue comment` sin aprobación explícita del usuario sobre el borrador completo del plan y las tareas.
4. **Cobertura 100 % de la spec.** Cada criterio de aceptación (`CA-*`) y caso límite (`CL-*`) del issue debe quedar cubierto por el plan y trazado al menos a una tarea (`T1`, `T2`, ...).
5. **Tareas pequeñas y verificables.** Cada tarea debe representar un bloque acotado en orden de dependencia, con los `CA-*`/`CL-*` que cubre y una línea observable **"Hecho cuando:"**.

## Flujo de trabajo

### 1. Leer la spec y el contexto del proyecto

1. Obtén el issue objetivo con `gh issue view <num> --comments` (o pide al usuario el contenido si `gh` no está disponible).
2. Lee `AGENTS.md`, `CONTRIBUTING.md` y el índice `docs/adr/README.md` (más los ADRs `Aceptados` que sean relevantes para este issue).
3. Inspecciona solo los archivos del repositorio estrictamente necesarios para entender la estructura actual y los puntos de integración.

### 2. Validar antes de planificar

Antes de redactar el plan, verifica:
- ¿Existen dudas abiertas (`[NECESITA ACLARACIÓN]`) o ambigüedades críticas en el issue?
- ¿El plan requiere una decisión arquitectónica relevante (nuevo stack, base de datos, autenticación, patrón transversal) sin ADR vigente?
- ¿Algún requisito contradice un ADR `Aceptado`?

Si detectas alguno de estos puntos, **repórtalo al usuario antes de planificar** (y si falta un ADR, sugiere redactarlo primero con `adr-generator`).

### 3. Redactar el borrador (Plan + Tareas)

Redacta el borrador siguiendo exactamente [plan-template.md](./plan-template.md):

- **ADRs aplicables:** lista los ADRs que rigen esta implementación (o indica si se requiere uno nuevo).
- **Enfoque técnico y archivos impactados:** módulos/archivos a crear o modificar y su responsabilidad.
- **Modelo de datos / contratos:** solo si aplica (endpoints, payloads, schemas, estados o interfaces clave).
- **Decisiones técnicas menores:** decisiones locales de implementación y alternativa descartada.
- **Estrategia de pruebas y verificación:** cómo se probará cada `CA-*` y `CL-*` (tests automatizados y/o pasos reproducibles).
- **Tareas (`T1`, `T2`, ...):** lista ordenada por dependencia con checkboxes `- [ ]`, indicando los `CA-*`/`CL-*` cubiertos y una condición verificable `Hecho cuando:`.

### 4. Compuerta de aprobación (STOP obligatorio)

Muestra el borrador completo del comentario (Plan + Tareas) al usuario y pregunta explícitamente si aprueba publicarlo en el Issue `#<num>` o si desea ajustar algo.

**Detente aquí.** No publiques comentarios en GitHub ni escribas código hasta recibir aprobación explícita.

### 5. Publicar el plan en el GitHub Issue (solo tras aprobación)

1. Verifica autenticación con `gh auth status`.
2. Publica el comentario usando `--body-file` (archivo temporal que se elimina al terminar) para evitar problemas de escape:
   ```bash
   gh issue comment <num> --body-file <archivo-temporal>
   ```
3. Devuelve el enlace del comentario creado.
4. **Fallback:** si `gh` no está instalado o autenticado, entrega el bloque Markdown listo para pegar manualmente como comentario en el Issue `#<num>`.

### 6. Siguiente paso (implementación controlada)

Recuerda al usuario:
- Verificar que trabaja en la rama del issue (`<nombre><inicial_primer_apellido><inicial_segundo_apellido>/<descripcion-corta>` creada desde `main`).
- Implementar **una tarea a la vez** (`T1`, luego `T2`, ...), verificando su línea `Hecho cuando:` antes de pasar a la siguiente y actualizando los checkboxes del comentario en GitHub.
