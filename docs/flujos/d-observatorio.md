# Observatorio y mapa público (flujo D)

Muestra dónde está la necesidad, dónde llegó la ayuda y dónde no. Todo lo público es agregado y anonimizado.

Función imprescindible que cubre: 10 (observatorio con mapa y métricas).

## Capas

| Capa | Contenido | Quién la ve |
|---|---|---|
| Afectación | Zonas afectadas; niveles de impacto disponibles | Pública |
| Necesidad y cobertura | Negocios registrados por zona; personas o negocios atendidos; ayudas programadas, reportadas y confirmadas, siempre separadas; tipos de apoyo distribuidos; zonas con necesidad reportada y poca atención | Pública |
| Operación logística | Entregadores activos y su ubicación; rutas y entregas asignadas; entregas pendientes, fallidas y confirmadas | Solo entidades autorizadas |

La capa pública se publica en Cloudflare Pages, sin sesión y solo con agregados; la operativa vive en el área privada de la entidad. Ver [arquitectura/vista-general.md](../arquitectura/vista-general.md) y el ADR [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md).

Las entregas fallidas son una vista que reúne las observadas o canceladas; la entrega no tiene un estado propio con ese nombre (ver [estados-de-la-entrega.md](./estados-de-la-entrega.md)).

## Reglas

- Nunca se muestra al público la ubicación exacta de comerciantes ni de entregadores.
- Las cifras se publican por zona, no por persona. Una zona publica su cifra solo si reúne al menos 5 personas distintas, aunque la cifra cuente negocios o entregas: cinco negocios de una misma persona no cumplen. Con menos, la cifra se publica como "menos de 5"; el cero se publica. Además, una supresión secundaria oculta las cifras que permitirían deducir una cifra oculta por diferencia (ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md)).
- Antes de publicar, una prueba automática intenta reidentificar a alguien por diferencia entre cifras. Si lo consigue, no se publica.
- Las rutas de entregadores son información operativa, restringida y temporal.
- Los agregados se calculan en la base de datos, no en el navegador ni en la capa pública, para que ningún dato individual salga del servidor (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)).

## Mapas y gráficas

Las decisiones están en el ADR [0009](../adr/0009-mapas-y-graficas.md).

- El mapa usa Leaflet con zonas hexagonales precalculadas.
- La malla se genera una vez en la base, con PostGIS. Un script de exportación escribe un GeoJSON por ciudad en `frontend/`, versionado en el repositorio, y Cloudflare Pages lo sirve con caché inmutable. Las cifras llegan aparte, desde la API.
- Las capas públicas y las privadas son distintas y las privadas exigen sesión.
- Las gráficas usan una librería liviana, elegida y justificada por su tamaño verificado.
- Debajo de cada mapa hay una tabla equivalente con las mismas cifras, por accesibilidad.

## Actualización

Las decisiones están en el ADR [0010](../adr/0010-actualizacion-en-vivo.md).

| Vista | Cómo se actualiza |
|---|---|
| Observatorio público | El proceso trabajador regenera el corte cada intervalo configurable, inicialmente de 60 segundos. La API lo sirve con Cache-Control público, y una regla de caché de Cloudflare sobre la ruta pública lo guarda en el borde con vigencia igual al intervalo; esa respuesta no lleva Set-Cookie. No hay conexión persistente |
| Mapa operativo privado | La API envía los cambios por Server-Sent Events, alimentados por LISTEN y NOTIFY de PostgreSQL. Si la conexión se corta, la interfaz sondea la API como respaldo |

## Desviación frente a la propuesta

La propuesta pide que, al confirmar una entrega, el observatorio refleje el cambio en la cifra de confirmadas. El equipo lo cumple en el siguiente corte y no al instante (ADR [0010](../adr/0010-actualizacion-en-vivo.md)): cada corte pasa antes la prueba de anonimización del ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md), y una conexión persistente por visitante cargaría la VPS con un número de conexiones que el equipo no controla. Con el intervalo inicial de 60 segundos, la cifra cambia como máximo 120 segundos después de la confirmación: hasta 60 para el siguiente corte y hasta 60 de caché. En la demostración del paso 9 el guion lo dice y el intervalo puede bajarse, con datos ficticios. El mapa operativo sí refleja el cambio sin recargar.

## Decisión del equipo (ADR 0008, 0009 y 0010)

La propuesta deja al equipo el umbral, las herramientas de mapas y la forma de actualizar. Lo siguiente no está en la propuesta:

- El mínimo se mide en personas distintas y no en registros, con supresión secundaria y una prueba de reidentificación antes de cada publicación (ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md)).
- Las zonas son celdas hexagonales y cada mapa lleva su tabla equivalente (ADR [0009](../adr/0009-mapas-y-graficas.md)).
- El observatorio público se actualiza por cortes con caché y el mapa operativo, por eventos del servidor (ADR [0010](../adr/0010-actualizacion-en-vivo.md)).

## Módulos que toca

Observatorio (lectura de agregados), Jornadas y entregas (lectura), Identidad y acceso (capa operativa).

## Criterios de aceptación (resumen)

Al confirmar una entrega, el observatorio refleja el cambio en la cifra de confirmadas en su siguiente corte y el mapa operativo lo refleja sin recargar; una entrega solo reportada nunca suma como confirmada; ninguna respuesta pública contiene nombres, teléfonos, documentos, puntajes individuales ni coordenadas exactas; una zona con menos de 5 personas distintas no publica su cifra ni se puede deducir por diferencia; el mapa permite distinguir zonas con necesidades reportadas y pocas entregas; cada mapa tiene su tabla equivalente.
