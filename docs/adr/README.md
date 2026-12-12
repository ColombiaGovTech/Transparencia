# Architecture Decision Records (ADRs)

Este directorio registra las decisiones arquitectónicas y técnicas relevantes del proyecto **Transparencia** (*por qué* se eligió una opción frente a otras).

## Reglas

- **Numeración secuencial:** `0001-titulo-corto.md`, `0002-...md`, etc.
- **Inmutabilidad:** una vez aceptado, un ADR no se reescribe para cambiar la decisión. Si cambia el criterio, crea un nuevo ADR y actualiza solo el campo **Estado** del anterior a `Reemplazado por [ADR-XXXX](./XXXX-nombre.md)`.
- **Plantilla:** usa [template.md](./template.md) (o la skill `adr-generator`).

## Estados

- `Propuesto`: en discusión o pendiente de aprobación en PR.
- `Aceptado`: decisión vigente que debe respetarse en el proyecto.
- `Reemplazado por ADR-XXXX`: sustituido por una decisión posterior.
- `Deprecado`: ya no aplica porque el componente o requisito dejó de existir.

## Índice de ADRs

| ID | Título | Estado | Fecha | Issue / PR |
| -- | ------ | ------ | ----- | ---------- |
| — | *Aún no hay ADRs registrados* | — | — | — |
