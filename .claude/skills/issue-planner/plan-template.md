## Plan técnico y tareas — Issue #<num>

### ADRs aplicables

<!-- Lista los ADRs vigentes que rigen este plan (ej. docs/adr/0001-....md), o indica N/A / "Requiere ADR nuevo". -->

- ...

### Enfoque técnico y archivos impactados

<!-- Qué módulos o archivos se crearán o modificarán y cuál es la responsabilidad de cada uno. -->

| Archivo / Módulo | Acción | Responsabilidad | Criterios (`CA-*` / `CL-*`) |
| ---------------- | ------ | --------------- | --------------------------- |
| `<ruta>` | Crear / Modificar | `<descripción breve>` | `CA-1` |

### Contratos / Modelo de datos

<!-- Omitir o marcar N/A si no aplica. Incluir endpoints, formatos JSON, props, comandos o interfaces clave. -->

- N/A

### Decisiones técnicas locales

<!-- Decisiones menores propias de este issue (las decisiones de arquitectura global van en docs/adr/). -->

- **Decisión:** `<elección>` — *Alternativa descartada:* `<opción>` por `<motivo>`.

### Estrategia de pruebas y verificación

<!-- Cómo se verificará objetivamente cada CA-* y CL-* (tests unitarios/integración o prueba manual reproducible). -->

- `CA-1`: `<test o verificación concreta>`
- `CL-1`: `<test o verificación concreta>`

---

## Tareas

<!-- En orden de dependencia. Implementar una tarea a la vez y verificar "Hecho cuando:" antes de avanzar. -->

- [ ] **T1:** `<descripción concreta de la tarea>`
  - **Cubre:** `CA-1`
  - **Hecho cuando:** `<condición observable y verificable, ej. comando de test o resultado exacto>`
- [ ] **T2:** `<descripción concreta de la tarea>`
  - **Cubre:** `CA-2`, `CL-1`
  - **Hecho cuando:** `<condición observable y verificable>`
