# ADR-0010: Observatorio por cortes cacheados y mapa operativo con eventos del servidor

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

TRAZA pide que el mapa operativo y el observatorio reflejen los cambios sin recargar a mano, y que al confirmar una entrega la cifra de confirmadas del observatorio cambie ([flujo D](../flujos/d-observatorio.md)). Las dos pantallas tienen lectores distintos.

El observatorio lo ve cualquiera, sin sesión, desde un sitio estático en Cloudflare Pages. Una conexión persistente por visitante cargaría la VPS con un número de conexiones que el equipo no controla, y cada cifra pública debe pasar la prueba del [ADR 0008](./0008-umbral-de-anonimizacion-en-agregados-publicos.md) antes de salir, así que "en vivo" para el público solo puede significar cortes periódicos. Esos cortes solo descargan a la VPS si Cloudflare los guarda en caché, y Cloudflare no guarda JSON por defecto: guarda según la extensión del archivo ([comportamiento por defecto](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/)). Sin una regla explícita, cada visitante llegaría a la VPS en cada intervalo. El mapa operativo lo ven pocas personas autenticadas y necesita las posiciones de los entregadores y los estados de las entregas durante la jornada. Ahí el flujo es siempre del servidor al navegador: las acciones del usuario ya viajan por peticiones normales.

## Decisión

1. El proceso trabajador regenera los agregados públicos cada cierto intervalo configurable: ejecuta la función del [ADR 0008](./0008-umbral-de-anonimizacion-en-agregados-publicos.md), corre la prueba de reidentificación y, si pasa, guarda el corte con su fecha. Si falla, queda el último corte válido. El intervalo inicial es de 60 segundos para la demostración con datos ficticios; con datos reales lo fija el responsable de privacidad, porque determina cuántos cambios caben entre dos cortes.

2. La API entrega el último corte en una ruta pública propia, con `Cache-Control: public` y `max-age` igual al intervalo ([MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cache-Control)) y sin `Set-Cookie`: Cloudflare no guarda una respuesta que lo traiga. Una regla de caché de Cloudflare sobre esa ruta la marca como elegible para caché, con Edge TTL "usar el encabezado Cache-Control si existe, no guardar si no" y Browser TTL que respeta el origen ([ajustes de Cache Rules](https://developers.cloudflare.com/cache/how-to/cache-rules/settings/)). La caché del borde atiende las lecturas de los visitantes y la VPS solo recibe las que la caché no tiene. El prefijo de la ruta lo fija el primer issue del observatorio y la regla se escribe para ese prefijo. La página pública vuelve a pedir el corte cuando vence el intervalo y muestra la fecha del corte. No hay conexión persistente.
   Una cifra puede tener hasta dos intervalos de antigüedad: uno de generación y uno de caché. La edad de una respuesta cuenta desde que el origen la sirvió ([Cloudflare](https://developers.cloudflare.com/cache/concepts/cache-control/)), así que se espera que la caché del navegador no sume un tercer intervalo. Esto se mide en staging con el encabezado `Age` y la fecha del corte; no está verificado.

3. El mapa operativo privado recibe eventos del servidor (SSE) por la misma sesión y el mismo origen que el resto de la interfaz. FastAPI trae soporte desde la versión 0.135.0 (`EventSourceResponse`), con un comentario de mantenimiento cada 15 segundos, `Cache-Control: no-cache` y `X-Accel-Buffering: no` ([documentación](https://fastapi.tiangolo.com/tutorial/server-sent-events/)).

4. La API mantiene una conexión a PostgreSQL dedicada y fuera del pool, que solo ejecuta `LISTEN`. psycopg 3 entrega las notificaciones con `Connection.notifies()` ([documentación](https://www.psycopg.org/psycopg3/docs/advanced/async.html)). Cada módulo emite su aviso con `pg_notify` dentro de la misma transacción que el cambio: PostgreSQL lo entrega solo cuando la transacción se confirma y lo descarta si se revierte ([documentación](https://www.postgresql.org/docs/current/sql-notify.html)).

5. El aviso lleva tipo de evento, identificadores opacos y marca de tiempo, nunca nombres, documentos, teléfonos ni coordenadas. La API lo reenvía solo a los flujos cuya sesión pertenece a la organización del evento, y la interfaz vuelve a pedir el dato por la API normal, bajo los permisos por fila.

6. El sondeo queda como respaldo. El navegador reconecta solo cuando el flujo se cierra. Si no logra abrirlo o lo pierde de forma repetida, la interfaz consulta cada 15 segundos. Si cae la conexión de escucha de la API, los avisos emitidos entretanto se pierden; al reconectar, la API envía a todos los flujos un aviso de resincronización y las interfaces recargan.

7. Cada pestaña abre un solo flujo y recibe todos los tipos de evento por él: sobre HTTP/1.1 el navegador permite 6 conexiones por dominio entre todas sus pestañas, y con HTTP/2 el valor negociado por defecto es 100 ([MDN](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events)). El ping de 15 segundos queda por debajo del `proxy_read_timeout` de Nginx, de 60 segundos por defecto ([Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html)), y, si el dominio pasa por Cloudflare, del tiempo de lectura por defecto de 125 segundos ([Cloudflare](https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-5xx-errors/error-524/)).

8. Desviación respecto de la propuesta de TRAZA, que pide que al confirmar una entrega el observatorio refleje el cambio: con cortes, lo refleja en el siguiente corte. Con el intervalo inicial de 60 segundos, la cifra cambia como máximo 120 segundos después de la confirmación (hasta 60 para el siguiente corte y hasta 60 de caché). Si el guion de la demostración exige menos, se baja el intervalo, con datos ficticios.

## Alternativas consideradas

- **WebSockets:** son bidireccionales y aquí solo hace falta servidor a navegador; además la reconexión habría que programarla, mientras que en SSE la hace el navegador.
- **Solo sondeo:** es lo más simple, pero retrasa la posición de un entregador hasta un intervalo y multiplica las peticiones. Se conserva como respaldo.
- **Servicio de tiempo real gestionado:** agrega un proveedor y saca los datos operativos de la VPS, donde el [ADR 0002](./0002-postgresql-con-permisos-en-la-base.md) deja la base sin puerto público.
- **Cola de mensajes externa (Redis u otra):** es un servicio más para un único servidor, y `LISTEN` y `NOTIFY` ya dan el aviso dentro de la transacción.
- **Publicar el corte como archivo estático en Pages o en almacenamiento de objetos:** evita la regla de caché, pero cada corte pasaría a ser un despliegue de Pages o una escritura con credencial propia en otro proveedor, y la VPS dejaría de ser el único origen de las cifras.
- **Observatorio público con SSE o WebSockets:** una conexión por visitante, y publicaría cifras antes de pasar la prueba de anonimización.

## Consecuencias

### Positivas
- No se agrega ningún componente de infraestructura: la caché del borde ya forma parte de Cloudflare.
- Los visitantes del observatorio no cargan la VPS: las lecturas del corte las atiende la caché, y la VPS recibe solo las que la caché no tiene.
- Un aviso nunca anuncia un cambio revertido, porque comparte transacción con el dato.
- El público nunca recibe una cifra que no haya pasado la prueba del [ADR 0008](./0008-umbral-de-anonimizacion-en-agregados-publicos.md).

### Negativas / Trade-offs
- El observatorio no es instantáneo: el cambio aparece en el siguiente corte, hasta 120 segundos después con el intervalo inicial, y el guion de la demostración lo dice.
- La regla de caché vive en el panel de Cloudflare, fuera del repositorio. Si se pierde o se escribe mal, cada visitante llega a la VPS sin que nada falle a la vista.
- Cada aviso del mapa operativo cuesta una petición adicional, aceptable con las pocas entidades y entregadores del MVP.
- Cada proceso de la API usa una conexión de base de datos solo para escuchar.

### Riesgos o acciones de seguimiento
- Registrar la regla de caché en [despliegue](../arquitectura/despliegue.md) y comprobar en staging, con una petición real, que la segunda lectura del corte devuelve `CF-Cache-Status: HIT` y que la respuesta no trae `Set-Cookie` ([estados de caché](https://developers.cloudflare.com/cache/concepts/cache-responses/)). Cloudflare identifica lo que guarda también por el encabezado `Origin` ([CORS](https://developers.cloudflare.com/cache/cache-security/cors)): probar con el origen de production y el de staging que cada uno recibe su `Access-Control-Allow-Origin`.
- La cola de notificaciones de PostgreSQL tiene 8 GB por defecto; si se llena, los commits que notifican fallan. Vigilar `pg_notification_queue_usage` y abrir la conexión de escucha en autocommit, para que nunca quede dentro de una transacción abierta.
- Probar que cortar la conexión de escucha produce el aviso de resincronización y que el mapa se recupera sin recargar a mano.
- Probar el flujo detrás de Nginx real con una conexión abierta de más de 60 segundos y servir el dominio por HTTP/2, para no depender del límite de 6 conexiones.
