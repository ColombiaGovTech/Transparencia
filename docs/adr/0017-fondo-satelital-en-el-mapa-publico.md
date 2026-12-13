# ADR-0017: Fondo satelital en el mapa público además de OpenStreetMap

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #110

## Contexto

El flujo de producto pide, para la ciudadanía, un mapa con menú de capas donde se elija el fondo de calles o el de satélite (paso C3). El [ADR 0009](./0009-mapas-y-graficas.md), decisión 5, fija como fondo las teselas de OpenStreetMap con atribución visible mientras el uso sea el de la demostración, y deja la dirección de las teselas como configuración para cambiarla en producción por un proveedor con contrato o por teselas propias. Ese ADR no menciona el satélite. Quien lo excluye es el documento de [lineamientos de diseño](../diseno/lineamientos.md) (dos filas de su tabla de decisiones), que lo atribuye al ADR 0009, y un comentario en `frontend/src/observatorio/mapa.jsx` que dice lo mismo.

Hoy el observatorio y el mapa operativo de la entidad tienen un selector de capas con dos fondos de OpenStreetMap, "Calles en gris" y "Calles a color", con zoom máximo de 18 en el mapa público y de 19 en el operativo. Falta un tercer fondo y un proveedor de imágenes.

La fuente evaluada es Esri World Imagery. Lo que se verificó el 2026-12-13:

- Los créditos de la capa son "Esri, Maxar, Earthstar Geographics, and the GIS User Community" ([documentación de la capa](https://doc.arcgis.com/en/data-appliance/latest/imagery-elevation/world-imagery.htm)). La página no da resolución ni fecha de la imagen por país: para Cali, Pereira y Manizales, sin verificar.
- Esri exige atribución en toda aplicación que use su tecnología ([guía legal de Esri Leaflet](https://developers.arcgis.com/esri-leaflet/terms-of-use/)). Sus preguntas frecuentes piden mostrar "Powered by Esri" y el crédito de los proveedores de datos, y dicen que el servicio de estilos de mapa base requiere una cuenta de ArcGIS Location Platform o de ArcGIS Online ([preguntas frecuentes](https://developers.arcgis.com/documentation/mapping-and-location-services/faq/)).
- La página de precios lista 2 millones de teselas de mapa base sin costo y 0,15 USD por cada 1.000 siguientes ([precios](https://location.arcgis.com/pricing/)).
- Sin verificar: el texto del acuerdo maestro de Esri, el del acuerdo de ArcGIS Location Platform y los términos propios del elemento World Imagery. Esas páginas no entregaron contenido legible en la consulta. Tampoco se pudo confirmar si un observatorio público de este tipo puede usar el servicio sin cuenta ni si le corresponde el plan gratuito. Alguien con una cuenta de Esri debe leerlos antes de aceptar la opción B.

Medición puntual del 2026-12-13, con una sola muestra: la tesela del centro de Cali a zoom 15 (x 9417, y 16069) pesó 29.825 bytes en OpenStreetMap (PNG) y 22.022 en Esri (JPEG). Una tesela no basta para comparar el consumo de datos de una sesión de mapa. El servicio de Esri respondió en esa dirección sin llave, y que responda no prueba que su uso esté permitido.

Ninguno de los dos fondos lleva datos de personas, y los marcadores por negocio siguen prohibidos (regla 4). Pedir teselas a un tercero le muestra la IP del visitante y la zona que mira: hoy a OpenStreetMap y, con satélite, también a Esri. Lo que cambia con el satélite es el detalle del terreno bajo cada hexágono, que a zoom alto deja ver edificios concretos.

El paso C3 menciona además una capa de comunas. El ADR 0009 descartó las zonas administrativas como unidad de agregación, y ese punto no se decide aquí.

## Decisión

Se propone la opción C. Durante la demostración, el mapa público y el operativo mantienen los dos fondos de OpenStreetMap. El satélite se decide junto con el proveedor de teselas de producción, que el ADR 0009 ya obliga a cambiar, y entra con los términos leídos y registrados en el issue de esa elección.

Razones:

- La condición para adoptarlo no está cumplida: sin los términos verificados no se puede afirmar que el uso previsto esté permitido.
- En el mapa, el dato son los hexágonos y el fondo orienta. Las calles ya cumplen esa función, y el ADR 0009 reconoce que los hexágonos no coinciden con los barrios que la gente reconoce.
- Elegir proveedor una sola vez evita tocar dos veces la configuración, la atribución y la llave.

## Alternativas consideradas

| Opción | A favor | En contra |
|---|---|---|
| A. Mantener solo OpenStreetMap, sin satélite | No cambia nada y no hay cuenta ni llave | No cumple el paso C3, y el servicio sin garantía de disponibilidad del ADR 0009 queda sin resolver |
| B. Adoptar el flujo ahora, con Esri World Imagery como tercer fondo | Cumple C3 en la demostración, con un cambio pequeño en un selector que ya existe | Exige cuenta y llave de Esri, su atribución, términos sin verificar y una llave visible en el navegador |
| C. Diferir el satélite a la elección del proveedor de producción (propuesta) | Se decide con los términos leídos y en un solo cambio | La demostración queda sin satélite |

## Consecuencias

### En el código

Si se adopta B, o cuando se adopte C con el proveedor de producción:

- `fondos()` en `mapa.jsx` agrega una capa de teselas con la dirección del proveedor y su atribución visible. El filtro gris de CSS no se aplica a la imagen. El zoom máximo del mapa público no sube de 18.
- El sitio es estático, así que la llave termina dentro del paquete que baja el navegador, aunque entre al build desde un secret del Environment (regla 6, [ADR 0003](./0003-configuracion-y-secretos.md)). Cualquiera puede leerla. Por eso se exige restringirla por dominio en el panel del proveedor; que el plan gratuito de Esri lo permita está sin verificar.
- Se actualizan las dos filas de `docs/diseno/lineamientos.md` que dicen que no hay satélite, los comentarios de `mapa.jsx` y de `mapa-operativo-leaflet.jsx`, y la línea del fondo en `docs/arquitectura/vista-general.md`. El estado del ADR 0009 pasa a "Aceptado, reemplazado en parte por ADR-0017", sin tocar su texto.
- `frontend/public/_headers` no cambia, porque el sitio no define Content-Security-Policy. Si se agrega una, `img-src` debe admitir el dominio del proveedor.

### En las pruebas

- Un caso nuevo en `frontend/scripts/probar-observatorio.mjs` comprueba que el selector ofrece el tercer fondo, que la atribución del proveedor está visible y que el zoom no pasa del máximo fijado.
- `gitleaks` sin hallazgos en el PR: la llave no entra al repositorio.

### En los datos y la privacidad

- Los datos de personas no cambian: las peticiones de teselas llevan coordenadas de tesela y la IP del visitante, sin cifras ni identificadores de zona.
- El pie del mapa nombra a cada proveedor de teselas con su atribución.
- A zoom alto, el satélite muestra edificios concretos bajo una celda con pocas personas. El zoom máximo se fija junto con el tamaño de celda, que el ADR 0009 fija al ver la densidad real de cada ciudad, de modo que una celda abarque varias manzanas. Si la imagen de las tres ciudades es anterior o posterior al sismo, sin verificar.

### Negativas y riesgos

- Con C, el mapa de la demostración no tiene satélite, que es lo que pide el flujo.
- Con B, la demostración depende de la cuenta de un tercero. Si Esri limita o cobra, el fondo falla y el selector debe conservar las calles como respaldo.
- Los dos proveedores publican imágenes con fechas distintas y la atribución no garantiza vigencia.

## Issue que se abriría si se acepta

Con C, ninguno ahora: el issue de elección del proveedor de teselas de producción incluye el satélite y la lectura de sus términos. Con B, "feat(observatorio): fondo satelital opcional con Esri World Imagery en el mapa público (C3)", cuyo primer paso es leer y registrar los términos de Esri.
