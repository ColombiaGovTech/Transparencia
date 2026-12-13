# Jornada, entrega y confirmación del beneficiario (flujo C)

TRAZA no solo registra que una ayuda existe: organiza su distribución y deja evidencia de lo que ocurrió.

Funciones imprescindibles que cubre: 8 (jornada y asignación de entregadores) y 9 (escaneo de QR y confirmación).

## Pasos

1. La entidad crea una jornada. Define zona, tipo de apoyo, beneficiarios y entregadores. Los candidatos de la zona llegan ordenados por el puntaje de recepción previa del tipo de apoyo de la jornada, con sus datos de necesidad al lado. El orden es orientativo: la entidad elige a quién incluir y aprueba la lista final.
2. La entidad asigna entregadores. Cada entregador tiene cuenta propia y ve únicamente sus jornadas y entregas: cuál ya entregó, cuál sigue y cuáles están pendientes.
3. Seguimiento de ruta, si alcanza el tiempo (diferenciador). La ubicación la comparte el entregador desde su web móvil, con permiso explícito, solo durante una jornada asignada; puede detenerla y se apaga al cerrar o cancelar la jornada. La entidad la ve en su mapa operativo, que se actualiza sin recargar (ADR [0010](../adr/0010-actualizacion-en-vivo.md)). Al acercarse (radio configurable, por ejemplo 300 m), el comerciante recibe un aviso por el canal conversacional, que fuera del registro solo notifica (ADR [0004](../adr/0004-canal-conversacional.md)). Con el chat web, ese aviso solo llega si el comerciante tiene la página abierta; con WhatsApp, cuando el número esté aprobado, llega por WhatsApp. El beneficiario nunca comparte ubicación en vivo.
4. El beneficiario confirma con su QR. El entregador escanea el QR con la cámara de su celular; el sistema muestra negocio, apoyo y entidad, y registra beneficiario, entrega, entregador, hora y evento de auditoría.

```mermaid
sequenceDiagram
  actor E as Entidad
  actor R as Entregador
  actor B as Beneficiario
  participant T as TRAZA
  E->>T: Crear jornada (zona, tipo de apoyo)
  T-->>E: Candidatos ordenados por puntaje, con motivos
  E->>T: Aprobar lista y asignar entregadores
  T-->>R: Entregas asignadas
  R->>T: Iniciar ruta (estado: en camino)
  R->>B: Llega al negocio
  R->>T: Escanear QR del beneficiario presente
  T->>T: ¿El QR pertenece a esta entrega? ¿Ya fue confirmada?
  T-->>R: Negocio, apoyo y entidad
  B->>T: Acepta la confirmación
  T->>T: Estado: confirmada; auditoría; recalcular puntaje
```

## Reglas

- El QR identifica al beneficiario, pero no demuestra por sí solo la recepción. La persona debe estar presente y aceptar la confirmación.
- El escaneo valida que ese beneficiario pertenece a esa entrega.
- Una entrega no se puede confirmar dos veces. Si la conexión del celular repite la petición de confirmar, la segunda no produce un segundo evento: la petición lleva una clave de idempotencia y devuelve el resultado de la primera.
- Si no hay teléfono o QR, existe un procedimiento alternativo autorizado que queda marcado para revisión, nunca como confirmada.
- Si el beneficiario niega la entrega o reporta un problema, la entrega pasa a observada y una persona la revisa.
- Un puntaje bajo no prueba que alguien no recibió ayuda, y uno alto no impide incluirlo.
- El entregador solo ve y confirma entregas asignadas a él; la base de datos lo hace cumplir (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)).

## Estados

Ver [estados-de-la-entrega.md](./estados-de-la-entrega.md).

## Módulos que toca

Jornadas y entregas, Identidad y acceso (QR), Puntaje (orden de la lista y recálculo), Auditoría. El área del entregador es una web móvil de la interfaz única en Cloudflare Pages, que llama a la API con credenciales (ADR [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md)).

## Decisión del equipo (ADR 0002 y 0010)

La propuesta fija el flujo y deja abiertas las decisiones técnicas. Lo siguiente lo añadió el equipo y no está en la propuesta:

- La clave de idempotencia en cada petición de confirmar, para que una conexión lenta que repite la petición no produzca una segunda confirmación (exigencia de [reglas](../producto/reglas.md)).
- Aceptación desde el celular del comerciante (#25): tras un escaneo válido del QR por el entregador, la entrega queda con una aceptación pendiente de 10 minutos (configurable) visible en "Mis apoyos" aunque su estado sea "En camino". El beneficiario puede aceptarla desde su propia sesión (o seguir aceptándola en el celular del entregador); el historial y la auditoría registran qué sesión aceptó (`beneficiario` o `entregador`), y ambas cuentan igual como entrega verificada.
- El aislamiento del entregador hecho cumplir en la base de datos, con permisos por fila (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)).
- El mapa operativo actualizado por eventos del servidor, con sondeo como respaldo (ADR [0010](../adr/0010-actualizacion-en-vivo.md)).

## Criterios de aceptación (resumen)

Una entidad crea una jornada, selecciona beneficiarios y asigna al menos un entregador; la lista se ordena por puntaje, muestra motivos y permite quitar o añadir a cualquiera; un entregador no puede ver ni confirmar entregas ajenas; el QR del beneficiario asignado confirma la entrega; un QR ajeno o revocado se rechaza con un mensaje claro; un segundo intento sobre la misma entrega se rechaza; la misma petición de confirmar repetida por la red produce una sola confirmación; al confirmar sube el puntaje de ese tipo de apoyo; una confirmación sin QR queda en revisión.
