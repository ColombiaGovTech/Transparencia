# ADR-0016: Catálogo público de oferta con fuente por fila y cruce por reglas con el negocio

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #113

## Contexto

Los flujos de TRAZA piden tres vistas de la oferta de apoyo: "Oferta para mí" del negocio afectado (paso A4) y la oferta institucional del observatorio público (pasos I7 y C5), que se ve sin sesión. El comerciante necesita saber qué créditos, apoyos en dinero, lugares para vender y alivios existen para su caso, quién los da, dónde aplican y qué piden. La entidad necesita lo mismo para orientar a quien atiende.

Hasta ahora todas las tablas de TRAZA eran de una organización y todos sus datos eran ficticios. La oferta es distinta: la publican el Gobierno, las gobernaciones, las alcaldías, las cajas de compensación, los gremios y la banca, son datos públicos y no son personales. Mostrarlos ficticios quitaría el valor de la pantalla; mostrarlos reales exige que cada oferta diga de dónde salió y cuándo se consultó.

## Decisión

1. Módulo `oferta` con dos tablas: `oferta` (catálogo) y `aviso_oferta` (aviso de posible elegible confirmado por una persona de la entidad).
2. El catálogo son datos reales y públicos, con fuente por fila. Cada oferta lleva `url_fuente`, `fecha_consulta` y, cuando la fuente la da, `fecha_corte_fuente`. Es la única excepción a la regla de datos ficticios del repositorio: su archivo de semilla declara `ficticio: false` y `publico: true`, y el esquema solo lo admite en tablas marcadas como `publica`. Se cargan solo las ofertas reales del catálogo de origen (58, corte del 12 de diciembre de 2026); las simuladas no entran.
3. El catálogo se lee sin sesión. La política de lectura de `oferta` es abierta (`USING (true)`) y no hay política de escritura: con RLS forzado, la aplicación no puede insertar, cambiar ni anular una oferta; el catálogo se carga con la semilla. `GET /api/oferta/ofertas` y `GET /api/oferta/ofertas/{codigo}` no piden sesión, igual que las cifras del observatorio. Una prueba exige que la única tabla pública no tenga organización, usuario, beneficiario, negocio ni columnas sensibles, y las pruebas de "sin claims no se ve nada" siguen valiendo para todas las demás tablas.
4. El cruce es por reglas explícitas, sin modelo de lenguaje. Excluyen: oferta cerrada o anulada, alcance que no cubre la ciudad del negocio (país, departamento o municipio por código DIVIPOLA) y sector que no corresponde a la actividad declarada. Lo que TRAZA no sabe del negocio (matrícula mercantil, certificado de afectación, población a la que se dirige, condiciones por verificar) no excluye: sale como "por confirmar". El cruce recibe solo la ciudad y la actividad; nunca nombre, documento ni teléfono.
5. El cruce con un negocio pide sesión y respeta las políticas del negocio: lo pide quien ve el negocio (su entidad o el propio comerciante). Otra entidad recibe "no encontrado".
6. La entidad confirma antes de avisar. `aviso_oferta` guarda quién confirmó, cuándo y los motivos recalculados en el servidor. Lo ve la entidad dueña y el comerciante del negocio; un aviso equivocado se anula con motivo y nunca se borra. Un aviso vigente por oferta y negocio.

## Alternativas consideradas

- **Ofertas ficticias:** se descartó porque la pantalla perdería su propósito y el dueño del producto pidió las ofertas reales.
- **Catálogo con sesión obligatoria:** se descartó porque los pasos I7 y C5 son públicos.
- **Rol `traza_publico` con permiso sobre `oferta`:** se descartó para no abrir una segunda vía de conexión en este cambio; la política abierta sobre `traza_aplicacion` sin claims da el mismo resultado y ya tiene prueba.
- **Cruce con modelo de lenguaje:** se descartó; las reglas son auditables, deterministas y no requieren enviar datos a un tercero.

## Consecuencias

### Positivas
- El comerciante ve ofertas reales con el porqué de cada una y lo que debe confirmar.
- Cada oferta es verificable en su fuente.
- El asistente consulta la oferta por el contrato (`listar_ofertas`, `ofertas_posibles_para`), sin tocar tablas ajenas.

### Negativas / Trade-offs
- El catálogo tiene un corte fijo; una oferta puede cerrarse en la fuente antes de que TRAZA lo refleje. La pantalla muestra la fecha de consulta y pide confirmar con la entidad.
- El sector se infiere de la actividad escrita en texto libre; si no se reconoce, la oferta sectorial sale como "por confirmar" en lugar de excluirse.

### Riesgos o acciones de seguimiento
- La regla 6 de AGENTS.md ("solo datos ficticios") no se modifica en este cambio: la decide el líder del repositorio. Si se acepta este ADR, la regla agrega "salvo catálogos públicos no personales con fuente por fila (ADR 0016)".
- 38 de las 58 ofertas están "por verificar" en su fuente; la tarjeta y el detalle lo muestran.
- Actualizar el catálogo exige una nueva carga con fuente y fecha por fila; no hay edición desde la API.
- Las portadas por tipo de apoyo usan una malla tipográfica; si se agregan imágenes, deben cumplir los lineamientos de diseño.
