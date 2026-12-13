# ADR-0018: Supresión secundaria hasta que lo oculto sume 0 o al menos 10

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #110

## Contexto

El [ADR 0008](./0008-umbral-de-anonimizacion-en-agregados-publicos.md) oculta toda cifra de 1 a 4 personas y, cuando lo oculto dentro de un total queda deducible por resta, oculta también la siguiente celda más pequeña. La simulación del corte (`src/app/modulos/observatorio/_calculo.py`) lo aplica así: si el total menos las zonas publicadas deja entre 1 y 4, oculta la zona publicada más pequeña y repite. La regla se detiene en cuanto lo oculto llega a 5. Lo mismo vale para la diferencia entre cifras relacionadas, como registradas y atendidas: debe ser 0 o al menos 5.

El flujo de producto pide más. Si lo oculto en una vista suma entre 1 y 9, se ocultan más celdas hasta que sume 0 o al menos 10, y todas las vistas aplican la misma regla sobre la misma fuente de cifras: el mapa, las tablas, las gráficas y la descarga CSV del paso C7.

Referencia externa: la política de CMS (Estados Unidos) no permite publicar valores de 1 a 10, permite el cero, y exige ocultar otra celda cuando un valor se puede derivar de un total conocido ([ResDAC](https://resdac.org/node/1506), consultada el 2026-12-13). El ADR 0008 ya la cita y fija k en 5, con k configurable. El 10 del flujo queda más cerca de ese criterio.

Marco legal: la Ley 1581 de 2012, artículo 4, literal f, dice que los datos personales, salvo la información pública, no pueden estar disponibles en Internet salvo que el acceso sea técnicamente controlable ([texto de la ley](https://www.alcaldiabogota.gov.co/sisjur/normas/Norma1.jsp?i=49981), consultado el 2026-12-13). Una cifra agregada que no permite identificar a nadie no es dato personal; una cifra oculta que se puede recuperar por resta puede dejar de serlo. Es una inferencia del equipo, no un concepto jurídico.

### Ejemplo numérico ficticio

Una ciudad ficticia con seis zonas y 83 personas registradas. Los números reales son los de la primera columna; las otras dos muestran qué publica cada regla.

| Zona | Personas (ficticio) | Hoy, ADR 0008 | Con el flujo |
|---|---|---|---|
| Z1 | 3 | menos de 5 | oculta |
| Z2 | 5 | reservado | oculta |
| Z3 | 9 | 9 | oculta |
| Z4 | 12 | 12 | 12 |
| Z5 | 40 | 40 | 40 |
| Z6 | 14 | 14 | 14 |
| Ciudad | 83 | 83 | 83 |
| Suma de lo oculto | | 8 | 17 |

Con la regla vigente, quien resta a 83 las zonas publicadas (9, 12, 40 y 14) obtiene 8, repartido entre Z1 y Z2. Como Z1 dice "menos de 5" y Z2 "reservado" (5 o más), Z1 solo puede valer 1, 2 o 3 y Z2 5, 6 o 7. Con la regla del flujo se restan 66 y quedan 17 repartidos entre tres celdas: Z1 sigue entre 1 y 4, sin estrecharse. El costo es que Z3, que sí llegaba a 5, deja de verse.

### Caso borde

Zonas de 1, 5, 5, 30 y 30 personas (71 en total). La regla vigente oculta Z1 y Z2, deja Z3 en 5, y la resta da 6. La prueba de reidentificación del ADR 0008 (`verificar()`) no marca nada, porque 6 es mayor que 4. Pero con 6 repartidos entre una celda de "menos de 5" y una de "5 o más", los dos valores quedan fijos: 1 y 5. La regla del flujo oculta también Z3, la suma es 11 y los tres valores siguen fijos: 1, 5 y 5. La suma mínima de 10 no basta por sí sola; lo que protege es que ninguna celda oculta quede acotada a un rango más estrecho que el de partida (1 a 4 las pequeñas, 5 en adelante las demás). Para restaurar ese rango en este caso hay que ocultar también Z4, es decir cuatro de las cinco zonas.

Los dos ejemplos se calcularon el 2026-12-13 con `_calculo.py` (commit a3a3585) y con un script aparte, fuera del repositorio, que aplica la regla propuesta y propaga rangos. Suponen que quien lee conoce el algoritmo, y lo conoce: el repositorio es público.

## Decisión

Se propone adoptar el flujo y completarlo con una comprobación por rangos (opción C):

1. Cuando lo oculto en un total publicado suma entre 1 y 9, se oculta la siguiente celda publicada más pequeña, y se repite hasta que sume 0 o al menos 10. El 10 es el parámetro `suma_oculta_minima`, de configuración, inicialmente 10.
2. La misma regla vale para la diferencia entre cifras relacionadas (registradas y atendidas, entregas de una zona y sus confirmadas): 0 o al menos 10 en lugar de 0 o al menos 5. El flujo no dice si este caso entra; se propone que sí, por coherencia, y se marca para confirmar con el líder.
3. La prueba previa a cada publicación (ADR 0008, decisión 4) agrega una comprobación por rangos. Con el total y los rótulos publicados, ninguna celda oculta puede quedar acotada a un rango más estrecho que el suyo de partida. Si falla, se oculta otra celda y se vuelve a comprobar; si no hay más celdas que ocultar, no se publica y queda el último corte válido.
4. Las cuatro vistas del flujo (mapa, tabla, gráficas y la descarga del paso C7, cuando exista) leen el mismo corte ya suprimido. Ninguna recalcula.

Razones:

- La regla vigente deja deducible un rango que el ADR 0008 quería proteger (ejemplo numérico) y su propia prueba no lo detecta (caso borde).
- El parámetro es de configuración, como k, y se puede bajar a 5 si los datos reales dejan casi todo oculto.
- La comprobación por rangos es una función corta (el script de los ejemplos la resuelve en unas veinte líneas) y cierra el caso que la suma sola no cierra.

## Alternativas consideradas

| Opción | A favor | En contra |
|---|---|---|
| A. Mantener el ADR 0008 | No cambia código ni prueba y oculta menos celdas | Deja los dos casos de arriba |
| B. Adoptar solo la suma del flujo (0 o al menos 10) | Es lo que pide el flujo y el cambio es una condición | El caso borde sigue fijando valores |
| C. B más la comprobación por rangos (propuesta) | Cubre el caso borde | Oculta más celdas |
| k igual a 10 para toda cifra | Una sola regla | Ya lo descartó el ADR 0008: suprime más celdas, sobre todo en las ciudades con menos registros |

## Consecuencias

### En el código

- `_calculo.py`: la condición del bucle pasa de "entre 1 y k − 1" a "entre 1 y suma_oculta_minima − 1", se agrega el parámetro y la regla de la diferencia entre registradas y atendidas toma el mismo valor. `verificar()` incorpora la propagación de rangos, y el bucle de supresión la usa para decidir si oculta otra celda.
- Esa función es una simulación (su encabezado dice que la reemplaza el issue #20). La función SQL de la base, donde el ADR 0008 manda calcular, nace con la regla nueva y con la misma comprobación.
- Se actualizan `docs/flujos/d-observatorio.md` y el glosario ("Supresión secundaria", "Umbral de anonimización"). El estado del ADR 0008 pasa a "Aceptado, reemplazado en parte por ADR-0018", solo en su decisión 2.

### En las pruebas

- `test_observatorio_publico.py` recibe los dos casos de arriba como datos sintéticos, con el resultado esperado de cada regla.
- Una prueba de propiedad con tamaños de zona aleatorios y semilla fija comprueba que la suma oculta de cada total es 0 o al menos 10, y que ningún rango queda más estrecho que el de partida.
- Una prueba comprueba que el mapa y la tabla muestran las mismas celdas ocultas.

### En los datos y la privacidad

- No se guarda dato nuevo. Cambia cuánto se oculta, no qué se recoge.
- Las entidades autorizadas siguen viendo las cifras completas en su portal (ADR 0008).
- Rótulos: hoy el corte distingue "menos de 5" (celda pequeña) y "reservado" (supresión secundaria), y esa diferencia es lo que fija los valores en el caso borde. Con un solo rótulo ("Dato protegido", como escribe el flujo), un lector que conoce el algoritmo solo sabe que Z1 vale entre 1 y 9 con la regla del flujo, y entre 1 y 5 con la vigente (cálculo del mismo script). La comprobación por rangos cubre el caso con los rótulos actuales. Unificar el rótulo se deja para decidir por separado, porque el lector pierde la información de que la cifra es "menos de 5".

### Negativas y riesgos

- Más celdas ocultas. En ciudades con pocas zonas por encima de 5 personas, la regla puede ocultar casi todo, como en el caso borde. La salida es el tamaño de celda (parámetro de la migración, [ADR 0009](./0009-mapas-y-graficas.md)) o subir el mínimo de personas por celda con los datos reales.
- La descarga CSV con filtros (paso C7) multiplica los cortes: cada combinación de filtros es otro corte que la prueba debe cubrir. No existe todavía en el repositorio.
- La diferencia entre dos cortes seguidos sigue sin cubrirse (ADR 0008, decisión 5).

## Issue que se abriría si se acepta

"feat(observatorio): supresión secundaria con suma oculta mínima de 10 y comprobación por rangos (ADR 0018)", ligado al issue que reemplaza la simulación del corte por la función SQL.
