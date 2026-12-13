# ADR-0007: Puntaje de recepción previa como combinación probabilística de evidencias

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

TRAZA ordena los candidatos de cada jornada por la probabilidad de que ya hayan recibido ese tipo de apoyo (función imprescindible 7). El puntaje ordena y nunca decide (regla 8), y muestra sus motivos ([reglas](../producto/reglas.md), [flujo del puntaje](../flujos/puntaje-recepcion-previa.md)).

Las evidencias llegan con distinta fuerza: una entrega confirmada con QR, una reportada, una línea de un archivo histórico, una coincidencia sin revisar. Una suma de puntos pasa de 100 % con pocas evidencias o necesita un tope que borra la diferencia entre una y tres. Un modelo entrenado necesita entregas etiquetadas que no existen y no se explica en una pantalla. La entidad necesita un número entre 0 y 100 % que solo suba cuando aparece evidencia nueva y que se reconstruya con una calculadora.

## Decisión

1. Hay un puntaje por beneficiario, tipo de apoyo y periodo. Una entrega de alimentos no mueve el de herramientas. Cada programa fija su periodo con fecha de inicio y de fin. El puntaje se calcula con el periodo del programa de la jornada que lo consulta, y una evidencia cuenta si su fecha cae dentro de ese periodo, sea cual sea el programa o la entidad de origen.

2. Las evidencias que cuentan se combinan como causas independientes, con el modelo noisy-OR ([Zhang y Poole, 1996](https://arxiv.org/abs/cs/9612101)). Sin evidencias, P vale 0 %.

   ```
   f = peso × certeza
   P = 1 − (1 − f1) × (1 − f2) × … × (1 − fn)
   ```

3. Pesos iniciales, configurables y sin calibrar:

   | Evidencia | Peso | Certeza (que sea de este beneficiario) |
   |---|---|---|
   | Entrega confirmada con QR | 0,95 | 1 |
   | Entrega reportada sin confirmar | 0,60 | 1 |
   | Ayuda histórica con vínculo exacto o confirmado | certeza de la fuente | 1 |
   | Coincidencia pendiente de revisión (banda muy alta o media) | certeza de la fuente | puntaje de coincidencia del [ADR 0006](./0006-conciliacion-de-registros.md), de 0 a 1 |
   | Entrega programada, asignada u observada | 0 | no aplica |

   La certeza de la fuente va de 0 a 1, se registra con la importación y tiene un máximo configurable, inicialmente 0,90, para que una entrega confirmada siempre pese más que una histórica. Una coincidencia confirmada pasa a certeza 1 y una rechazada deja de contar. Solo las coincidencias de banda muy alta y media generan evidencia mientras una persona no las resuelve; la banda baja no genera ninguna.

4. Para que las evidencias sean independientes, una entrega o ayuda cuenta una sola vez con su estado más avanzado (la confirmada reemplaza a la reportada), y si dos registros describen la misma ayuda (beneficiario, tipo, entidad y fecha) cuenta el de mayor factor. Una evidencia fuera del periodo o sin fecha no entra al cálculo y se muestra como tal.

5. El módulo de puntaje recibe los eventos internos (beneficiario registrado, importación guardada, coincidencia resuelta, cambio de estado de una entrega), actualiza su tabla de evidencias y recalcula P desde todas las vigentes, no de forma incremental, de modo que repetir un evento no cambia el resultado. Cada recálculo inserta una fila con P, las evidencias que cuentan y las que no (con la razón), la fecha y la versión de los parámetros; nada se sobrescribe ([ADR 0002](./0002-postgresql-con-permisos-en-la-base.md)).

6. El puntaje solo ordena, de menor a mayor. Ninguna consulta filtra por él, y una prueba de aceptación comprueba que un beneficiario con 100 % se puede añadir a una jornada.

7. Solo las entidades autorizadas ven los motivos, junto al puntaje, y cada una ve el detalle únicamente de lo suyo (regla 5).
   - Evidencias de la propia entidad: una línea por evidencia que cuenta, de mayor a menor factor, con tipo, archivo de origen, fecha, certeza, factor y puntaje acumulado de las líneas propias. Debajo, las propias que no cuentan y la razón ("programada", "en revisión", "sin fecha", "fuera del periodo", "vínculo rechazado").
   - Evidencias de otra entidad que cuentan: una sola línea, "evidencia de otra entidad", sin nombrar la entidad ni decir qué entregó, en qué archivo, cuándo ni con qué factor. Revela lo mismo que la clase "posible duplicado" del [ADR 0006](./0006-conciliacion-de-registros.md) y nada más. Las de otra entidad que no cuentan no se muestran.
   - El puntaje total incluye ambas: el puntaje existe para evitar la entrega repetida entre entidades.
   La pantalla aclara que un puntaje bajo indica ausencia de evidencia en los datos disponibles, no prueba de que no haya recibido. Ni el público ni los entregadores ven puntajes.

### Ejemplo hipotético

Datos ficticios, con una fuente histórica de certeza 0,70 y una coincidencia de puntaje 0,50.

| Paso | Qué ocurre | Factores | P |
|---|---|---|---|
| 1 | Una entrega reportada | 0,60 | 60 % |
| 2 | Aparece una ayuda histórica con coincidencia pendiente (0,70 × 0,50 = 0,35) | 0,60 y 0,35 | 1 − 0,40 × 0,65 = 74 % |
| 3 | Una persona confirma la coincidencia | 0,60 y 0,70 | 1 − 0,40 × 0,30 = 88 % |
| 4 | El QR confirma la entrega y reemplaza a la reportada | 0,95 y 0,70 | 1 − 0,05 × 0,30 = 98,5 % |

Un beneficiario sin evidencias tiene 0 % y sale primero.

## Alternativas consideradas

- **Suma ponderada con tope en 100:** no se lee como probabilidad y el tope borra la diferencia entre una y varias evidencias.
- **Niveles fijos (alto, medio, bajo):** no ordenan dentro de un nivel y esconden cuánto aporta cada evidencia.
- **Modelo entrenado:** no hay entregas etiquetadas y sus motivos no caben en la sencillez que pide la regla 8.
- **Umbral que excluya a quien lo supere:** lo prohíben las reglas 7 y 8.

## Consecuencias

### Positivas
- El cálculo se reproduce a mano desde los motivos guardados.
- P queda entre 0 y 100 %, y una evidencia nueva nunca lo baja.

### Negativas / Trade-offs
- La independencia solo se cumple en parte: un duplicado no detectado sobrestima P y manda al beneficiario más abajo en la lista.
- Los valores no están calibrados: 74 % es una estimación ordenada, no una frecuencia observada. El puntaje de coincidencia del [ADR 0006](./0006-conciliacion-de-registros.md) es una similitud, y entra al cálculo como certeza sin ser todavía una probabilidad.
- Una ayuda sin fecha no pesa hasta que alguien la complete.
- La diferencia entre el puntaje total y el que suman las líneas propias deja ver el peso combinado de las evidencias de otras entidades. No revela quién las entregó, qué, en qué archivo ni cuándo, pero sí un orden de magnitud: por ejemplo, distingue una entrega confirmada de una reportada. Se acepta porque el puntaje solo se muestra a entidades autorizadas y el responsable de privacidad lo revisa antes de un piloto.

### Riesgos o acciones de seguimiento
- Calibrar con las primeras jornadas: comparar el puntaje con lo que el beneficiario declara al recibir y ajustar con una [curva de calibración](https://scikit-learn.org/stable/modules/calibration.html). Hasta entonces la pantalla rotula el valor como estimación.
- Confirmar con las entidades el máximo de certeza (0,90) y el tratamiento de las evidencias sin fecha.
- Probar con datos sintéticos que repetir, reordenar o anular un evento deja el mismo puntaje.
- Probar que la entidad A no obtiene de los motivos ningún dato de la entidad B: ni nombre, ni identificador, ni archivo, ni fecha, ni factor individual, ni cuántas evidencias tiene. Solo la línea "evidencia de otra entidad" y el efecto en el total.
