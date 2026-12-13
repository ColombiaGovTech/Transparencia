# Capas de zonas (DANE)

Las capas de los mapas del observatorio y del mapa operativo de la entidad salen de tres cosas:

| Archivo | Qué trae | Fuente y corte |
|---|---|---|
| `prioridad/CIUDAD.geojson` | Hexágono de 400 m, prioridad 1, 2 o 3, puntaje, negocios y afectación | Método hex400-v1, corte 12/12/2026 |
| `capas-dane/CIUDAD.json` | Por zona: `ipm` (IPM promedio de las manzanas, en %) y `golpe` (componente de daño del sismo, de 0 a 1) | DANE, IPM por manzana, censo 2018; daño: ver la ficha de `prioridad/ficha.json`; corte 12/12/2026 |
| `capas-dane/ciudades-dane.json` | Cifras de ciudad (informalidad y desocupación GEIH ago-oct 2026; IPM municipal del censo 2018) | Copia fiel de `dane_tres_ciudades_2026-12-13.csv`, con su fuente, publicación y consulta |
| `limites/CIUDAD.geojson` | Límite municipal | DANE, Marco Geoestadístico Nacional |

Los valores de `capas-dane/CIUDAD.json` se unen a la zona por su identificador (`CAL-H-0001`). Van en un archivo aparte porque `scripts/probar-observatorio.mjs` fija las seis propiedades exactas de `prioridad/*.geojson`.

## Cómo se calculan

El IPM de una zona es el promedio del IPM de sus manzanas ponderado por las personas del censo 2018. Las manzanas sin IPM (valor 0 o ausente) no entran; una zona sin ninguna manzana con IPM queda en `null` y el mapa la rotula "sin dato". Sin IPM quedan 93 de 443 zonas en Cali, 150 de 254 en Pereira y 47 de 147 en Manizales.

`golpe` es el componente de golpe del método: 0,7 de daño observado (percentil dentro de la ciudad) más 0,3 de intensidad del ShakeMap del USGS (evento us6000tjl2). Una zona sin daño observado en Cali o Manizales no prueba ausencia de daño: la cobertura es parcial y solo cuenta la intensidad.

## Cómo se regeneran

El script repite el cálculo de hex400-v1 desde las manzanas del panel de focalización (que no están en este repositorio) y compara cada zona con `prioridad/CIUDAD.geojson`: identificador, puntaje, prioridad, negocios, comuna y afectación. Si una sola no coincide, no escribe nada. El 13/12/2026 coincidieron las 844 zonas.

```
cd frontend
python3 -I src/zonas/exportar_capas_dane.py \
  --manzanas RUTA/focalizacion/web/datos \
  --ciudades-csv RUTA/dane_tres_ciudades_2026-12-13.csv
```

`RUTA/focalizacion/web/datos` es la carpeta con `cali.geojson`, `pereira.geojson` y `manizales.geojson` por manzana (salida de `03_construir_manzanas.py` del panel). Solo usa la biblioteca estándar de Python.

## Reglas de lectura

- La suma de negocios de las zonas no se publica como total de la ciudad.
- Los puntajes y el componente de daño se comparan dentro de cada ciudad.
- La GEIH (área metropolitana) y el IPM (municipio) van en tarjetas separadas y no se suman ni se comparan entre sí.
- No entran puntos individuales: ni la capa de afectaciones de la Alcaldía de Cali ni las manzanas de la muestra GEIH.
