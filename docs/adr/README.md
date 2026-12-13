# Architecture Decision Records (ADRs)

Este directorio registra las decisiones arquitectónicas y técnicas relevantes del proyecto **Transparencia** (*por qué* se eligió una opción frente a otras).

## Reglas

- **Numeración secuencial:** `0001-titulo-corto.md`, `0002-...md`, etc.
- **Inmutabilidad:** una vez aceptado, un ADR no se reescribe para cambiar la decisión. Si cambia el criterio, crea un nuevo ADR y actualiza solo el campo **Estado** del anterior a `Reemplazado por [ADR-XXXX](./XXXX-nombre.md)`.
- **Plantilla:** usa [template.md](./template.md) (o la skill `adr-generator`).

## Estados

- `Propuesto`: en discusión o pendiente de aprobación en PR.
- `Aceptado`: decisión vigente que debe respetarse en el proyecto.
- `Aceptado, reemplazado en parte por ADR-XXXX`: sigue vigente, salvo la decisión que reemplaza el ADR posterior.
- `Reemplazado por ADR-XXXX`: sustituido por una decisión posterior.
- `Deprecado`: ya no aplica porque el componente o requisito dejó de existir.

## Índice de ADRs

| ID | Título | Estado | Fecha | Issue / PR |
| -- | ------ | ------ | ----- | ---------- |
| [0001](./0001-topologia-y-lenguaje-de-la-api.md) | Topología híbrida por sensibilidad del dato y API en Python | Aceptado, reemplazado en parte por 0012 | 2026-12-12 | #9 |
| [0002](./0002-postgresql-con-permisos-en-la-base.md) | PostgreSQL en la VPS con permisos por fila y sin borrados | Aceptado | 2026-12-12 | #9 |
| [0003](./0003-configuracion-y-secretos.md) | Configuración en appsettings.json y llaves solo como secrets | Aceptado | 2026-12-12 | #9 |
| [0004](./0004-canal-conversacional.md) | Chat web propio en el MVP y adaptador de WhatsApp por webhook | Aceptado, reemplazado en parte por 0014 | 2026-12-12 | #9 |
| [0005](./0005-transcripcion-de-audio.md) | Transcripción de voz con una interfaz por capacidad y Azure AI Speech | Aceptado | 2026-12-12 | #9 |
| [0006](./0006-conciliacion-de-registros.md) | Conciliación en el servidor con reglas exactas y comparación difusa | Aceptado | 2026-12-12 | #9 |
| [0007](./0007-calculo-del-puntaje-de-recepcion-previa.md) | Puntaje de recepción previa como combinación probabilística de evidencias | Aceptado | 2026-12-12 | #9 |
| [0008](./0008-umbral-de-anonimizacion-en-agregados-publicos.md) | Mínimo de 5 personas por zona en toda cifra pública | Aceptado | 2026-12-12 | #9 |
| [0009](./0009-mapas-y-graficas.md) | Mapas con Leaflet y zonas hexagonales, gráficas con Chartist | Aceptado | 2026-12-12 | #9 |
| [0010](./0010-actualizacion-en-vivo.md) | Observatorio por cortes cacheados y mapa operativo con eventos del servidor | Aceptado | 2026-12-12 | #9 |
| [0011](./0011-modelo-de-lenguaje-para-la-extraccion.md) | Claude de Anthropic por API para la extracción de campos, con inferencia en Estados Unidos | Aceptado | 2026-12-12 | #9 |
| [0012](./0012-interfaz-unica-en-cloudflare-pages.md) | Interfaz única en Cloudflare Pages que consume la API con CORS y credenciales | Aceptado | 2026-12-12 | #28, #30 |
| [0013](./0013-react-tailwind-y-shadcn-en-la-interfaz.md) | React, Tailwind y shadcn/ui en la interfaz, con los tokens de TRAZA | Aceptado | 2026-12-12 | #14 |
| [0014](./0014-telegram-como-canal-mensajeria.md) | Telegram Bot API como canal vigente y selección por configuración sobre el mismo motor | Propuesto | 2026-12-13 | #97 |
| [0015](./0015-don-dato.md) | Don Dato responde con ayudas curadas y un modelo de lenguaje como respaldo, sin actuar por la persona | Propuesto | 2026-12-13 | #121 |
| [0016](./0016-catalogo-de-oferta-y-cruce-por-reglas.md) | Catálogo público de oferta con fuente por fila y cruce por reglas con el negocio | Propuesto | 2026-12-13 | #113 |
| [0017](./0017-fondo-satelital-en-el-mapa-publico.md) | Fondo satelital en el mapa público además de OpenStreetMap | Propuesto | 2026-12-13 | #110 |
| [0018](./0018-supresion-secundaria-hasta-0-o-al-menos-10.md) | Supresión secundaria hasta que lo oculto sume 0 o al menos 10 | Propuesto | 2026-12-13 | #110 |
| [0019](./0019-aviso-de-tratamiento-antes-del-primer-dato.md) | Aviso de tratamiento aceptado antes del primer dato del comerciante | Propuesto | 2026-12-13 | #110 |
| [0020](./0020-entregador-con-alias-y-codigo.md) | Entregador con alias y código asignado por la entidad | Propuesto | 2026-12-13 | #110 |
| [0021](./0021-nombre-de-la-otra-entidad-en-lo-que-traza-aporta.md) | Nombre de la otra entidad en lo que TRAZA aporta a quien carga un listado | Propuesto | 2026-12-13 | #110 |
| [0022](./0022-openpyxl-solo-en-desarrollo.md) | openpyxl pasa a las dependencias de desarrollo | Propuesto | 2026-12-13 | #128 |
| [0023](./0023-whatsapp-por-kapso.md) | WhatsApp por Kapso, elegido con la variable del canal | Propuesto | 2026-12-13 | rama `efrainbr/whatsapp-kapso` |
| [0024](./0024-la-entidad-publica-su-oferta.md) | La entidad publica su oferta en el catálogo, con contacto institucional | Propuesto | 2026-12-13 | #168 |
