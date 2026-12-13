# ADR-0006: Conciliación en el servidor con reglas exactas y comparación difusa

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #9, #109

## Contexto

Las entidades suben archivos sin plantilla y un comerciante puede aparecer en varios con variaciones: "Panadería El Sol" y "Panaderia Sol", un teléfono con y sin indicativo, una dirección abreviada de dos maneras. TRAZA debe señalar esas coincidencias para evitar entregas duplicadas, sin excluir a nadie (reglas 7 y 8), con umbrales visibles y sin que el cruce entre entidades revele quién recibió qué en otra (regla 5).

El documento se guarda como seudónimo HMAC ([ADR 0002](./0002-postgresql-con-permisos-en-la-base.md)): sirve para igualdad exacta, no para comparación aproximada. Nombres, teléfonos y direcciones son datos personales: un modelo de lenguaje que los compare los enviaría a un proveedor externo y no dejaría un número que explique la decisión. El módulo de puntaje, además, necesita un valor con sus motivos, no un sí o un no.

Según la documentación de rapidfuzz, consultada el 2026-12-12, sus comparadores devuelven un número de 0 a 100 y admiten un puntaje mínimo (`score_cutoff`). `token_sort_ratio` ordena las palabras antes de comparar, y `token_set_ratio` devuelve 100 si una cadena es subconjunto de la otra, de modo que "Juan" y "Juan Pérez" puntuarían como idénticos ([comparadores](https://rapidfuzz.github.io/RapidFuzz/Usage/fuzz.html)). La librería tiene licencia MIT y requiere Python 3.11 o superior; la versión 3.14.7 se publicó el 2026-12-01 ([PyPI](https://pypi.org/pypi/rapidfuzz/3.14.7/json)).

## Decisión

1. La conciliación corre en el servidor, en el módulo Conciliación, sin modelo de lenguaje en ninguna etapa: ningún dato personal sale hacia un proveedor. La ejecuta la API o el proceso trabajador con el mismo código.
2. La evidencia exacta es el seudónimo del documento y el teléfono normalizado (solo dígitos, con indicativo del país). Como el teléfono se guarda cifrado, se compara por un índice HMAC con una llave distinta de la del documento.
3. La evidencia difusa se calcula con rapidfuzz sobre el nombre del negocio, el representante y la dirección, tras normalizarlos (minúsculas, sin tildes ni signos, abreviaturas de dirección expandidas). El comparador base es `fuzz.token_sort_ratio`; `token_set_ratio` no se usa solo.
4. Dos señales de apoyo completan la comparación: la ubicación y los identificadores de la fuente.
   - Ubicación: la base calcula la distancia en metros entre los puntos de los dos negocios con `ST_Distance` sobre el sistema de coordenadas proyectado de la ciudad, en metros: la función devuelve la distancia plana en las unidades de ese sistema ([documentación](https://postgis.net/docs/ST_Distance.html), [ADR 0009](./0009-mapas-y-graficas.md)). La señal baja a medida que crece la distancia y vale 0 pasado un umbral configurable. La pantalla de revisión muestra la distancia, no las coordenadas.
   - Identificadores de la fuente: los códigos que el archivo de una entidad asigna al beneficiario o al negocio, por ejemplo un número de registro propio. Dos registros coinciden por este código solo si vienen de la misma entidad, porque otra entidad puede usar el mismo código para otra persona.
   Ninguna de las dos basta por sí sola: sin evidencia exacta ni similitud del nombre del negocio o del representante, la coincidencia no pasa de la banda baja. Pesan menos que el documento y el teléfono.
5. El puntaje de coincidencia va de 0 a 1 (las similitudes de rapidfuzz, de 0 a 100, se reescalan) y combina la evidencia exacta, la similitud de cada campo y las señales de apoyo, con pesos configurables. El documento pesa más que el teléfono, porque un teléfono compartido no prueba identidad. El mismo teléfono con el mismo nombre de local (similitud de al menos 0,90 tras normalizar) suma además una evidencia propia, con el motivo escrito "mismo teléfono y mismo local" y un peso de 0,60, menor que el del documento. El supuesto es que compartir teléfono y local a la vez es mucho menos frecuente que compartir solo uno de los dos; no está medido. Con los pesos iniciales esa pareja puntúa 0,91 y queda en la banda muy alta; antes de sumar la evidencia propia puntuaba 0,775 y quedaba en la media (#109). El peso y el umbral quedan sin calibrar, como el resto. El teléfono solo o el nombre del local solo no llegan a la banda muy alta. Se guarda con sus motivos, y el módulo de puntaje lo usa como certeza de la evidencia mientras la coincidencia no se confirma ([ADR 0007](./0007-calculo-del-puntaje-de-recepcion-previa.md)).
6. Hay tres bandas, muy alta, media y baja, con umbrales configurables y visibles en la pantalla de revisión; cada cambio queda en la auditoría. La muy alta propone la vinculación bajo reglas estrictas, la media va a revisión humana y la baja mantiene los registros separados.
7. Ninguna banda vincula por sí sola: toda vinculación la confirma una persona (regla 1). El módulo emite un evento cuando propone una coincidencia y otro cuando una persona la resuelve, confirmada o rechazada, y el módulo de puntaje los consume.
8. El cruce entre entidades devuelve solo "posible duplicado" (el mismo beneficiario con el mismo tipo de apoyo en otra entidad) o "posible complemento" (con otro tipo), sin entidad, apoyo ni puntaje, y solo sobre registros del padrón de la propia entidad. La línea "evidencia de otra entidad" que el [ADR 0007](./0007-calculo-del-puntaje-de-recepcion-previa.md) muestra en los motivos del puntaje revela lo mismo que la clase "posible duplicado", y nada más.

## Alternativas consideradas

- **Modelo de lenguaje que decide si dos registros son la misma persona:** enviaría datos personales a un proveedor, no deja un valor reproducible ni un umbral visible, y la regla 1 reserva la decisión a una persona.
- **Solo igualdad exacta:** no detecta variantes de escritura, así que los duplicados pasarían sin señal.
- **Comparación difusa en PostgreSQL con pg_trgm:** mantiene los datos en la base y mide la similitud de 0 a 1 ([pg_trgm](https://www.postgresql.org/docs/current/pgtrgm.html)). Se descarta como motor principal porque la normalización del español, los pesos por campo y las pruebas con casos concretos se escriben y explican mejor en Python. Queda para acotar candidatos si el volumen lo exige.
- **Enlace probabilístico con Splink:** aplica el modelo de Fellegi y Sunter y entrena sin datos etiquetados ([Splink](https://moj-analytical-services.github.io/splink/)), pero agrega un motor de ejecución y sus pesos no son números que la entidad ajuste a mano. Se reconsidera cuando existan pares verificados por personas.

## Consecuencias

### Positivas
- Cada coincidencia se explica con sus campos y valores, y los umbrales son visibles y ajustables.
- Ningún dato personal sale del servidor durante la conciliación.
- Las reglas se prueban con tablas de casos: tildes, abreviaturas, teléfonos con y sin indicativo, homónimos.

### Negativas / Trade-offs
- El puntaje de coincidencia mide similitud y no es todavía una probabilidad calibrada.
- Comparar nombres y direcciones obliga a descifrarlos en la memoria del servidor.

### Riesgos o acciones de seguimiento
- Revisar con pares verificados por personas el peso de 0,60 y el umbral de 0,90 de "mismo local": un teléfono compartido por dos negocios de nombre genérico ("Tienda", "Panadería") puede proponer una vinculación que una persona debe rechazar.
- Calibrar umbrales y pesos con pares verificados por personas antes de un piloto: umbrales bajos llenan la revisión y altos dejan pasar duplicados. Mientras no se calibre, el puntaje de coincidencia es una similitud y no una probabilidad, aunque el [ADR 0007](./0007-calculo-del-puntaje-de-recepcion-previa.md) lo use como certeza.
- Definir cómo se acotan los candidatos (por ciudad, por ejemplo) antes del primer archivo grande, porque comparar cada registro con todos crece con el volumen.
- Escribir pruebas que intenten obtener del cruce entre entidades algo más que la clase.
- Definir con las entidades qué identificadores de la fuente traen sus archivos y fijar el umbral de distancia con negocios reales de cada ciudad antes del primer archivo grande.
