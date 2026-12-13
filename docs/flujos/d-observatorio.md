# Observatorio y mapa público (flujo D)

Muestra dónde está la necesidad, dónde llegó la ayuda y dónde no. Todo lo público es agregado y anonimizado.

Función imprescindible que cubre: 10 (observatorio con mapa y métricas).

## Portada

El observatorio es la página de inicio y no pide sesión (pasos I1 a I3). Arriba dice qué es TRAZA en una línea y muestra la tira de las cinco preguntas que responde sobre cada apoyo: quién entrega, quién recibe, dónde, cuándo y qué. Debajo, sin sesión, van las dos entradas: "Soy un negocio afectado", que lleva al registro, con el enlace para seguir su apoyo, y "Represento una entidad", que lleva al ingreso. Con sesión iniciada las entradas no se ofrecen.

## Ciudades

Cali, Pereira (DIVIPOLA 66001) y Manizales (17001), cada una con siete zonas hexagonales de 500 m. Las zonas de Pereira y Manizales se centran en la cabecera municipal según la DIVIPOLA (datos.gov.co, conjunto `gdxc-w37w`, consultado el 2026-12-11). Debajo de las zonas, el mapa traza el límite municipal oficial como contexto, sin cifras ni interacción: DANE, Marco Geoestadístico Nacional 2025 (`Serv_DIVIPOLA_MGN_2025`, capa 317 Municipio), simplificado con Douglas-Peucker a 0,0003 grados, unos 30 m. Por esa simplificación no sirve para decidir si un predio cae dentro del municipio. Los archivos están en `frontend/src/zonas/limites/` y cada uno declara su fuente y su fecha de consulta; el pie de la página las repite.

## Embudo por ciudad

Pasos I4 y C2. Cinco pasos de personas distintas, cada uno parte del anterior: registrados (personas con un negocio registrado en la ciudad), verificados, con apoyo (alguna entrega programada, reportada o confirmada), entregados (reportada o confirmada) y confirmados por quien recibe (con su QR). "Verificados" se muestra como "sin dato": el registro todavía no guarda una verificación del negocio, y el paso no se calcula hasta que exista.

Registrados y confirmados son las mismas celdas de la tira de la ciudad, así que lo que una vista protege la otra también. Los pasos del medio se publican solo por ciudad. Si entre dos pasos publicados la diferencia queda entre 1 y 4 personas, uno de los dos sale como "dato protegido": primero el paso del medio, para no quitarle a la tira una cifra publicable, y la prueba de reidentificación revisa también el embudo antes de publicar.

Además, los dos pasos del medio se ocultan juntos, para que uno solo no diga cuál diferencia es la chica. Antes de publicar, la prueba acota cada paso oculto con la cadena y con los conteos de entregas, que nunca son menos que las personas con entrega; si así se deduce el valor exacto de un grupo de 1 a 4 personas, se oculta un conteo más. Un total de ciudad oculto tampoco puede quedar a la vista sumando sus zonas: si todas están publicadas, se oculta también la más pequeña.

## Las cinco preguntas por ciudad

Debajo de la tira, la página responde las cinco preguntas con cifras agrupadas del mismo corte. Quién recibe remite al embudo y dónde, al mapa por zona. Qué se entrega (tipo de apoyo del programa), quién entrega (tipo de entidad, sin su nombre: el corte público no lleva textos de los registros) y cuándo (semana de la jornada) cuentan entregas hechas, es decir, reportadas o confirmadas. Cada categoría se publica solo con al menos 5 personas distintas. Si la tira deja conocer el total de entregas hechas, el total menos lo publicado de una dimensión no puede quedar entre 1 y 4; si no lo deja conocer, ninguna dimensión sale completa, para que no lo revele.

## Comparación entre ciudades

Por ciudad, la proporción de personas registradas que confirmaron con su QR que recibieron el apoyo, con las dos cifras publicadas en el mismo corte. Si una de las dos está protegida, no hay proporción y se dice por qué.

## Dónde buscar primero

Capa de contexto con datos públicos, versión `hex400-v1` (corte 2026-12-12): hexágonos de 400 m de radio, una malla distinta de las zonas de cifras. Cada manzana del DANE entra al hexágono que contiene su centro y solo quedan las zonas con unidades económicas. El puntaje combina tres componentes en percentil dentro de cada ciudad: unidades económicas del visor del CNUE 2021 (40 %), categoría de pobreza multidimensional por manzana ponderada por las personas del censo de 2018 (30 %) y golpe del sismo (30 %: 70 % edificaciones con daño observado, tomando por manzana el mayor conteo entre fuentes, y 30 % intensidad del ShakeMap del USGS, evento us6000tjl2). La prioridad 1 es el 20 % superior de cada ciudad; la 2, el siguiente 30 %; la 3, el resto. Los puntajes no se comparan entre ciudades, una zona ausente no prueba ausencia de afectación y el conteo del visor no es el total oficial de negocios de la ciudad. La capa no usa datos de personas ni registros de TRAZA, y no asigna apoyos. Archivos en `frontend/src/zonas/prioridad/`, con su ficha.

## Exportar lo que se ve

"Descargar CSV" baja la ciudad elegida con el mismo corte, k y supresión de la pantalla: totales, embudo, cifras por zona y la capa de prioridad con su fuente. Las cifras protegidas salen con su rótulo, nunca como número. "Imprimir o guardar PDF" imprime la página sin menú ni controles (paso C7).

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
