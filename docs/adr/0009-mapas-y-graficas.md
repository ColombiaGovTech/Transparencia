# ADR-0009: Mapas con Leaflet y zonas hexagonales, gráficas con Chartist

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

El observatorio tiene que cargar en celulares de gama baja con poca conectividad (criterio "accesible de verdad" de TRAZA). Muestra capas públicas (afectación, necesidad y cobertura), mientras la plataforma privada muestra capas operativas (entregadores, rutas, entregas) que nunca pueden salir al público ([flujo D](../flujos/d-observatorio.md)). La regla 4 prohíbe publicar ubicaciones exactas: el mapa público solo puede dibujar zonas.

Dos razones técnicas fijan el diseño. Si las cifras viajan dentro de la geometría, cada actualización reenvía los polígonos y la caché del navegador no sirve. Y si la malla solo tuviera celdas donde hay registros, la existencia de una celda ya diría dónde hay negocios.

## Decisión

1. El mapa usa Leaflet 1.9.4, licencia BSD-2-Clause, tanto en el observatorio público como en la interfaz privada. Su sitio oficial lo describe con un peso de "just about 40 KB of JS" ([leafletjs.com](https://leafletjs.com/)). En el paquete de npm, `dist/leaflet.js` pesa 147.552 bytes y 42.445 comprimido con gzip nivel 9, más 3.534 de CSS comprimido. Empaquetado con esbuild (minificado, gzip nivel 9), el método de las gráficas de la decisión 6, pesa 43.438 bytes comprimido (todo medido el 2026-12-12). Leaflet 2.0 sigue en beta (beta.6 del 2026-12-03) y no se usa.

2. Las zonas son celdas hexagonales generadas en la base con PostGIS (`ST_HexagonGrid`, desde PostGIS 3.1.0, [documentación](https://postgis.net/docs/ST_HexagonGrid.html)) sobre un sistema de coordenadas proyectado, porque la teselación es planar en el sistema de los límites. Cada celda tiene un identificador estable en una tabla de zonas. La malla cubre toda el área de la ciudad que atiende TRAZA, haya o no registros. El tamaño de celda es un parámetro de la migración que la genera. La ubicación exacta de un negocio se convierte en identificador de zona dentro de la base.

3. Geometría y cifras viajan por separado, y la geometría la publica Pages, no la API.
   - La migración que genera la malla (decisión 2) no entrega la geometría al navegador. Un script de exportación escribe un GeoJSON por ciudad dentro de `frontend/src/zonas/`, con el código de la ciudad como nombre, y ese archivo se versiona en el repositorio: la geometría casi no cambia y cada cambio entra por PR.
   - El archivo lleva el identificador de zona como única propiedad y coordenadas en WGS84, que exige la especificación GeoJSON y a las que el script transforma desde el sistema proyectado de la malla, con 6 decimales (`maxdecimaldigits` de [`ST_AsGeoJSON`](https://postgis.net/docs/ST_AsGeoJSON.html), que esa documentación sugiere para muchos mapas). La forma no se simplifica: cada celda es un hexágono.
   - El observatorio importa el archivo con `?url`: Vite pone el hash del contenido en el nombre de los archivos que el código referencia ([documentación](https://vite.dev/guide/assets)) y Pages lo sirve con `Cache-Control: public, max-age=31536000, immutable` ([MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cache-Control)). El encabezado se fija en `frontend/public/_headers`, que Vite copia a la raíz de `dist/` y Pages aplica a los archivos estáticos ([documentación](https://developers.cloudflare.com/pages/configuration/headers/)). Pages admite 25 MiB por archivo ([límites](https://developers.cloudflare.com/pages/platform/limits/)); el tamaño del GeoJSON se mide al exportarlo.
   - Una prueba comprueba que las geometrías redondeadas siguen siendo válidas y que los identificadores del archivo son los de la tabla de zonas que crean las migraciones.
   - Las cifras son un JSON aparte, el corte del [ADR 0008](./0008-umbral-de-anonimizacion-en-agregados-publicos.md), que sirve la API ([ADR 0010](./0010-actualizacion-en-vivo.md)). El navegador las une a la geometría por identificador de zona.

4. Las capas públicas viven en el observatorio de Cloudflare Pages: la geometría como archivo estático y las cifras desde la API. Las operativas solo existen en la interfaz privada, con sesión y permisos por fila, y el paquete público no incluye su código.

5. El fondo del mapa son teselas de OpenStreetMap con la atribución visible, mientras el uso sea el de la demostración. Su [política](https://operations.osmfoundation.org/policies/tiles/) las ofrece sin garantía de disponibilidad y exige que el navegador envíe el encabezado Referer, así que no se usa `Referrer-Policy: no-referrer`. La dirección de las teselas es configuración: para producción se cambia por un proveedor con contrato o por teselas propias.

6. Las gráficas usan Chartist 2.4.0, licencia MIT o WTFPL, solo con barras y líneas. Dibuja SVG con estilos CSS. Su sitio oficial anuncia 14,5 kB para el núcleo más la gráfica de líneas, minificado y comprimido ([chartist.dev](https://chartist.dev/)). Medido el 2026-12-12 con esbuild (minificado, gzip nivel 9) sobre los paquetes de npm, importando solo barras y líneas:

   | Librería | Versión | Gzip (bytes) | Licencia |
   |---|---|---|---|
   | Chartist | 2.4.0 | 18.222 | MIT o WTFPL |
   | uPlot | 1.6.32 | 23.035 | MIT |
   | Frappe Charts | 2.3.0 | 28.634 | MIT |
   | Chart.js | 4.6.3 | 64.408 | MIT |

   La versión se fija exacta y todas las gráficas pasan por un solo módulo de la interfaz, para que cambiar de librería cueste un archivo.

7. Debajo de cada mapa va una tabla por ciudad, con una fila por zona y las mismas cifras, generada del mismo JSON; las celdas suprimidas dicen "menos de 5". El color no es el único canal ([WCAG 2.2, criterio 1.4.1](https://www.w3.org/TR/WCAG22/)). Una gráfica que muestre otras cifras lleva su propia tabla.

## Alternativas consideradas

- **MapLibre GL JS 6.22.0:** dibuja con WebGL mapas de teselas vectoriales ([documentación](https://maplibre.org/maplibre-gl-js/docs/)). Sus dos archivos de distribución suman unos 455.000 bytes comprimidos, más de diez veces Leaflet, y el mapa de TRAZA solo dibuja polígonos y puntos sobre un fondo plano.
- **Zonas administrativas (comunas o barrios):** cada ciudad las define distinto y no son comparables entre las tres.
- **Cifras dentro del GeoJSON:** obliga a reenviar la geometría en cada corte y anula la caché.
- **Servir la geometría desde la API:** Cloudflare guarda en caché según la extensión del archivo y no por tipo de contenido, y `.geojson` no figura en su lista por defecto ([comportamiento por defecto](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/)); haría falta una regla de caché más, y cada descarga volvería a la VPS cuando la caché del borde venza.
- **Marcadores por negocio:** exponen la ubicación exacta, que la regla 4 prohíbe.
- **uPlot:** dibuja en canvas ([README](https://github.com/leeoniya/uPlot)), que no deja elementos individuales en el documento para el CSS ni para las tecnologías de apoyo, y está pensada para series temporales densas, no para las pocas barras y líneas de TRAZA. Su peso, 1,3 veces el de Chartist, es un dato secundario.
- **Chart.js y Frappe Charts:** pesan 3,5 y 1,6 veces lo de Chartist para los mismos tipos de gráfica, según la tabla.

## Consecuencias

### Positivas
- Mapa y gráficas suman unos 62.000 bytes comprimidos de JavaScript (43.438 de Leaflet y 18.222 de Chartist, ambos medidos con esbuild y gzip nivel 9).
- La geometría se descarga una vez; cada corte transfiere solo cifras.
- Las zonas son uniformes y comparables entre ciudades, y la malla no revela dónde hay negocios.

### Negativas / Trade-offs
- La versión mayor 2.0.0 de Chartist se publicó el 2026-10-16, hace menos de dos meses.
- Los hexágonos no coinciden con los barrios que la gente reconoce; el fondo con calles ayuda a ubicarlos.
- La geometría es parte del código del observatorio: cambiar el tamaño de celda exige regenerar el archivo, abrir un PR y desplegar Pages.
- Las teselas gratuitas de OpenStreetMap no ofrecen garantía de servicio.

### Riesgos o acciones de seguimiento
- Fijar el tamaño de celda al ver la densidad real de cada ciudad: celdas pequeñas dejan más zonas en "menos de 5" ([ADR 0008](./0008-umbral-de-anonimizacion-en-agregados-publicos.md)).
- Probar el mapa y la tabla en un celular de gama baja antes de la demostración.
- Si Chartist falla en una gráfica, la tabla correspondiente sigue mostrando la cifra.
- En el primer build del observatorio, comprobar que el GeoJSON sale de Vite con el hash en el nombre y que una petición a staging devuelve un solo `Cache-Control`: en `_headers`, un encabezado repetido se une con coma y Pages no avisa del conflicto.
