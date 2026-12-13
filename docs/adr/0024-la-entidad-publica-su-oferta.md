# ADR-0024: La entidad publica su oferta en el catálogo, con contacto institucional

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #168

## Contexto

Según el ADR 0016, el catálogo de oferta se carga con la semilla y la aplicación no lo escribe. Con eso, para que el catálogo cambie hay que editar `ofertas.json` y desplegar. El dueño del producto decidió que la oferta la cargue cada entidad desde su área, con la información que necesita el comerciante. Esa información incluye un contacto, que hoy no existe en ninguna oferta (tareas T8 y T13 de la lista priorizada del 2026-12-13).

Las 58 ofertas reales del catálogo actual son de entidades públicas, cajas de compensación y bancos que no tienen cuenta en TRAZA. Las organizaciones de TRAZA son ficticias.

## Decisión

Este ADR reemplaza el punto 3 del ADR 0016. Los demás puntos siguen vigentes.

1. La misma tabla `oferta` recibe las ofertas de las entidades. Se le agregan estas columnas:
   - `organizacion_id`: la organización dueña.
   - `origen`: vale `entidad` o `catalogo_referencia`.
   - Contacto: `contacto_canal`, `contacto_valor` y `contacto_horario`.
   - `fecha_cierre`.

   El estado admite además `borrador`.
2. Las 58 ofertas reales quedan como `catalogo_referencia`, sin organización dueña. Nadie las escribe desde la aplicación, igual que antes. No se asignan a una organización ficticia, para no atribuirle a una entidad inventada una oferta de MinCIT o de Bancóldex.
3. Una oferta de origen `entidad` la crean, publican, cierran y anulan los roles `entidad` y `admin` de su organización. `consulta` no escribe: la tabla vuelve a tener las restrictivas `consulta_no_inserta` y `consulta_no_actualiza`.
4. El contenido de una oferta no se edita. Solo cambian el estado (de borrador a publicada, y de borrador o publicada a cerrada, sin retroceso) y las marcas de anulación. Para corregir una oferta se anula con motivo y se crea otra. Un disparador lo hace cumplir en la base.
5. Cualquiera lee lo que no es borrador, también sin sesión. El borrador lo ve solo su organización.
6. Una oferta de entidad lleva un contacto institucional obligatorio: correo, línea telefónica, WhatsApp de la entidad, sitio web o punto de atención presencial. También lleva el enlace oficial (`url_fuente`). El oferente lo asigna el servidor con el nombre de la organización, para que una entidad no publique a nombre de otra. Quién la creó queda en la auditoría encadenada, no en una columna pública.
7. El catálogo de referencia recibe el contacto publicado por cada oferente: `contacto_telefono`, `contacto_correo`, `contacto_alcance` (específico de la oferta o línea general del oferente), `contacto_url_info`, `contacto_evidencia` y `contacto_fecha`. La base exige que un teléfono o un correo lleve la página donde se vio y la fecha de consulta. Las ofertas cuyo contacto no se pudo verificar quedan solo con el enlace oficial. En la ficha, el botón "Pedir más información" lleva a ese enlace y debajo se muestra de dónde salió el contacto.
8. La oferta se publica sin aprobación previa. Queda auditada y el público la ve como "publicada por la entidad". La aprobación por un administrador de TRAZA puede llegar con el registro de entidades (T12).

## Alternativas consideradas

- **Tabla aparte para la oferta de la entidad:** se descartó porque el dueño del producto quiere que la carga de la entidad sea la forma normal de alimentar el catálogo, no un anexo. Con dos tablas, el cruce, el filtro por entidad y Don Dato tendrían que unir dos fuentes.
- **Asignar las 58 ofertas reales a organizaciones ficticias:** se descartó porque atribuiría autoría falsa.
- **Anular las 58 ofertas reales:** se descartó porque el catálogo quedaría casi vacío y se perdería la oferta real con fuente.
- **Permitir editar el contenido:** se descartó porque no deja volver al estado anterior. El público podría ver un requisito distinto del que leyó ayer, sin rastro.

## Consecuencias

### Positivas
- La entidad publica y cierra su oferta sin un despliegue.
- Cada oferta de entidad trae a quién contactar y el enlace oficial.
- Los permisos viven en la base: el veedor no escribe y una entidad no toca la oferta de otra.

### Negativas / Trade-offs
- La tabla pública tiene ahora `organizacion_id`. No es un dato personal, pero cambia una prueba que exigía una tabla pública sin organización. La API pública no devuelve esa columna.
- Corregir una errata obliga a anular y crear de nuevo.

### Riesgos o acciones de seguimiento
- Una entidad puede publicar algo erróneo hasta que lo anule. Mitigación: auditoría y anulación con motivo. Seguimiento: aprobación con la T12.
- El contacto debe ser institucional. La API rechaza un celular colombiano en el canal de teléfono y exige un correo con dominio, pero no puede saber si una línea fija es personal. La pantalla lo pide de forma explícita.
- Las ofertas que carguen las organizaciones ficticias de staging son ficticias, y la pantalla las rotula así mientras la organización sea de la simulación.
