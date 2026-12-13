# Documentación de TRAZA

TRAZA coordina, ejecuta y verifica entregas de apoyo a comerciantes afectados por el sismo en Cali, Pereira y Manizales. Una entidad sabe a quién ayudar, organiza la jornada, el entregador entrega y el comerciante confirma con su QR. La ciudadanía ve qué llegó, dónde y cuánto, sin datos personales.

Esta carpeta está dividida en capas que no se mezclan. Cada una tiene una sola fuente de verdad.

| Capa | Carpeta | Responde | Cómo cambia |
|---|---|---|---|
| Producto | [producto/](./producto/) | Qué es el MVP, para quién y cuándo está terminado | PR al documento |
| Flujos | [flujos/](./flujos/) | Qué hace cada actor, paso a paso, y qué reglas aplican | PR al documento |
| Arquitectura | [arquitectura/](./arquitectura/) | Cómo se construye: topología, módulos, datos, seguridad, despliegue | PR al documento |
| Decisiones | [adr/](./adr/) | Por qué se eligió una opción técnica frente a otras | ADR nuevo; uno aceptado no se reescribe |
| Desarrollo | [desarrollo/](./desarrollo/) | Contratos entre módulos, el [guion de demo](./desarrollo/guion-demo.md) que los integra de punta a punta y el [tablero](./desarrollo/tablero-funcional.md) de lo que sigue simulado | PR al documento |

Cada documento distingue lo que viene de la propuesta de lo que añadió el equipo: lo segundo se rotula como "Decisión del equipo" con el ADR que lo decide.

Los criterios de aceptación de cada función no viven aquí: van en su GitHub Issue (skill `spec-generator`, una spec por issue). Cada issue enlaza la sección del flujo que implementa, para que el criterio no quede copiado en dos lugares.

[Lineamientos de diseño de TRAZA](./diseno/lineamientos.md) · identidad, componentes, tokens y criterios de revisión de interfaces.

## Orden de lectura

1. [producto/mvp-traza.md](./producto/mvp-traza.md): el reto, el alcance y el criterio de terminado.
2. [producto/reglas.md](./producto/reglas.md): las ocho reglas que ninguna decisión técnica puede romper y las exigencias técnicas que se derivan de ellas.
3. [producto/actores-y-permisos.md](./producto/actores-y-permisos.md): quién ve qué. El [glosario](./producto/glosario.md) define los términos.
4. Los flujos, en orden: [A](./flujos/a-registro.md), [B](./flujos/b-ingesta-y-conciliacion.md), [puntaje](./flujos/puntaje-recepcion-previa.md), [C](./flujos/c-jornada-y-entrega.md), [estados](./flujos/estados-de-la-entrega.md), [D](./flujos/d-observatorio.md).
5. [arquitectura/vista-general.md](./arquitectura/vista-general.md): topología, módulos y fronteras. Después, [despliegue](./arquitectura/despliegue.md), [modelo de dominio](./arquitectura/modelo-de-dominio.md) y [seguridad y privacidad](./arquitectura/seguridad-y-privacidad.md).
6. Referencia rápida del stack y la infraestructura: [arquitectura/stack-e-infraestructura.md](./arquitectura/stack-e-infraestructura.md).
7. Los ADR, desde su [índice](./adr/README.md).

## Decisiones de arquitectura

Los trece ADR están aceptados desde el 12 de diciembre de 2026. El estado y la fecha de cada uno están en el [índice](./adr/README.md). Si el criterio cambia, se crea un ADR nuevo que reemplaza al anterior.

| ADR | Qué decide |
|---|---|
| [0001](./adr/0001-topologia-y-lenguaje-de-la-api.md) | Observatorio estático en Cloudflare Pages, monolito modular de ocho módulos y API en Python; su decisión de servir la interfaz privada desde la VPS la reemplaza el 0012 |
| [0002](./adr/0002-postgresql-con-permisos-en-la-base.md) | PostgreSQL con PostGIS, permisos por fila, migraciones solo hacia adelante, nada se borra, seudónimo del documento y cifrado por campo |
| [0003](./adr/0003-configuracion-y-secretos.md) | Configuración en appsettings.json generado por el CD y toda llave como secret |
| [0004](./adr/0004-canal-conversacional.md) | Chat web propio en el MVP y adaptador de WhatsApp por webhook |
| [0005](./adr/0005-transcripcion-de-audio.md) | Transcripción de voz detrás de una interfaz, con Azure AI Speech en East US 2 y sin guardar el audio |
| [0006](./adr/0006-conciliacion-de-registros.md) | Conciliación en el servidor con reglas exactas y comparación difusa, sin modelo de lenguaje y con revisión humana |
| [0007](./adr/0007-calculo-del-puntaje-de-recepcion-previa.md) | Puntaje de recepción previa como combinación probabilística de evidencias |
| [0008](./adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md) | Mínimo de 5 personas distintas por zona en toda cifra pública |
| [0009](./adr/0009-mapas-y-graficas.md) | Mapas con Leaflet y zonas hexagonales, gráficas con Chartist |
| [0010](./adr/0010-actualizacion-en-vivo.md) | Observatorio por cortes con caché y mapa operativo con eventos del servidor |
| [0011](./adr/0011-modelo-de-lenguaje-para-la-extraccion.md) | Claude de Anthropic por API para la extracción de campos, con inferencia en Estados Unidos y un aviso previo que nombra proveedor y país |
| [0012](./adr/0012-interfaz-unica-en-cloudflare-pages.md) | Interfaz única en Cloudflare Pages: observatorio y áreas con sesión en `frontend/`, que llama a la API con CORS y credenciales solo desde los orígenes permitidos |
| [0013](./adr/0013-react-tailwind-y-shadcn-en-la-interfaz.md) | React, Tailwind y componentes al estilo shadcn/ui en `frontend/`, con el tema armado desde los tokens de TRAZA y cada página cargada aparte |

## Origen

El producto y los flujos se basan en la propuesta de MVP de TRAZA escrita por Daniel Ballesteros (diciembre de 2026). La arquitectura y los ADR parten de esa propuesta y de la infraestructura que este repositorio despliega: un pipeline de Cloudflare Pages para la interfaz y un pipeline de VPS para la API, escrita en FastAPI.
