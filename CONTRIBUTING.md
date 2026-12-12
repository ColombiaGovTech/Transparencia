# Guía de contribución

## Ramas

Se trabaja con **1 rama por issue**, creada siempre desde `main` actualizado, siguiendo el formato:

```text
<nombre><inicial_primer_apellido><inicial_segundo_apellido>/<descripcion-corta>
```

- Todo en minúsculas, sin espacios ni tildes (usa guiones `-` si la descripción tiene varias palabras).
- Ejemplo: `santiagojs/pipelines`.

## Pull Requests

Al crear un Pull Request (PR), **siempre debe quedar enlazado al issue correspondiente en la sección _Development_** de GitHub:

- **Automático (recomendado):** incluye en la descripción del PR una palabra clave de cierre como `Closes #<número>`, `Fixes #<número>` o `Resolves #<número>`. Esto vincula el issue automáticamente en **Development** y lo cierra al hacer merge.
- **Manual:** selecciona el issue directamente en el panel lateral derecho del PR, bajo la sección **Development**.

## Architecture Decision Records (ADRs)

Las decisiones arquitectónicas y técnicas relevantes se registran en `docs/adr/` usando la plantilla [docs/adr/template.md](./docs/adr/template.md) (o la skill `adr-generator`).

- **Cuándo crear un ADR:** cambios de stack, infraestructura/despliegue, modelo de datos, autenticación, integraciones externas clave o patrones que afecten a todo el proyecto.
- **Inmutabilidad:** un ADR `Aceptado` no se reescribe si cambia la decisión; se crea uno nuevo (`000X-...md`) que marca el anterior como `Reemplazado por ADR-000X`.
- **Flujo:** el ADR viaja en el mismo PR del issue correspondiente (o en un issue dedicado) y se registra en el índice [docs/adr/README.md](./docs/adr/README.md).

## Configuración para agentes de IA

Este repositorio mantiene una única fuente de verdad para instrucciones y *skills* reutilizables entre distintos agentes (Claude Code, Antigravity, Gemini CLI, etc.).

### Reglas e instrucciones

- **`CLAUDE.md`**: archivo de entrada para Claude Code; solo contiene `@AGENTS.md` para importar automáticamente las reglas del proyecto sin duplicarlas.
- **`AGENTS.md`**: fuente única de verdad con el contexto e instrucciones del proyecto (comandos, estilo, reglas y verificaciones).

Edita siempre `AGENTS.md`; no dupliques reglas en `CLAUDE.md`.

### Skills (`.claude/skills/` y `.agents/skills`)

- **Claude Code — carpeta canónica (`.claude/skills/<nombre-skill>/SKILL.md`):** fuente única de verdad donde viven las *skills* del proyecto.
- **Antigravity, Gemini CLI y otros agentes (`.agents/skills`):** enlace simbólico relativo en Git (`../.claude/skills`) que apunta a la carpeta canónica.

#### Skills disponibles y flujo SDD

1. **`spec-generator`** — Define el *qué y por qué* (sin código), pide aprobación y publica la spec como **GitHub Issue** (`1 spec = 1 issue`).
2. **`adr-generator`** *(cuando aplica decisión arquitectónica)* — Registra el ADR en `docs/adr/` con aprobación previa y actualiza `docs/adr/README.md`.
3. **`issue-planner`** — A partir de un issue aprobado, genera el **Plan técnico + Tareas (`T1`, `T2`, ...)**, pide aprobación y lo publica como **comentario en el mismo Issue** antes de programar.

#### Mantenimiento

Edita y agrega nuevas *skills* únicamente dentro de `.claude/skills/`. Gracias al enlace simbólico, Antigravity, Gemini CLI y demás agentes compatibles con `.agents/skills` verán los cambios automáticamente.

#### Clonación y uso en Windows

En **macOS y Linux**, el enlace simbólico `.agents/skills` funciona automáticamente al clonar el repositorio.

En **Windows**, para que Git cree el enlace simbólico real:

1. Activa el **Modo de desarrollador** en Windows (*Configuración → Sistema → Para programadores*).
2. Clona con soporte de symlinks habilitado:
   ```powershell
   git clone -c core.symlinks=true <url-del-repo>
   ```
3. Si ya habías clonado el repositorio sin symlinks (y `.agents/skills` aparece como archivo de texto):
   ```powershell
   git config core.symlinks true
   git checkout -- .agents/skills
   ```

**Alternativa si tu sistema Windows no permite symlinks:**
- **Claude Code:** seguirá funcionando sin cambios porque lee directamente `.claude/skills/`.
- **Antigravity y Gemini CLI:** si necesitas usarlos sin permisos de symlinks, puedes copiar manualmente el contenido de `.claude/skills/` a `.agents/skills/` en tu copia local (sin subir esa copia al repositorio) y sincronizarlo cuando haya cambios.
