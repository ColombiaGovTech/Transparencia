# Puntaje de recepción previa

Transversal a los flujos A, B, C y D. Función imprescindible 7.

Cada beneficiario tiene, por tipo de apoyo y periodo, una probabilidad de 0 a 100 % de que ya haya recibido ese apoyo. No es una regla determinista ni decide quién recibe: sirve para que la entidad vea primero a quienes probablemente no han recibido nada y después, en orden, a los demás.

La decisión de cálculo está en el ADR [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md).

## Cómo se calcula

Cada evidencia independiente aporta un peso, que se multiplica por su certeza (de 0 a 1). Las evidencias se combinan por beneficiario, tipo de apoyo y periodo:

P = 1 - producto de (1 - peso de la evidencia x certeza)

Cada evidencia que se suma acerca P a 1 sin pasarlo, y una evidencia de peso 0 no cambia el resultado.

| Evidencia | Peso inicial |
|---|---|
| Entrega confirmada con QR en TRAZA | 0,95 |
| Entrega reportada sin confirmar | 0,6 |
| Ayuda en archivo histórico de una entidad | Según el nivel de certeza de la fuente |
| Coincidencia pendiente de revisión, de banda muy alta o media | Según el puntaje de la coincidencia |
| Coincidencia de banda baja | No genera evidencia |
| Entrega programada o asignada | 0 |
| Entrega observada | 0 mientras se revisa |

Los valores numéricos son iniciales y se calibran. Los pesos y la duración del periodo son configurables; el periodo se define por programa.

El puntaje se calcula con el periodo del programa de la jornada que lo consulta. Una evidencia cuenta si su fecha cae dentro de ese periodo, sea cual sea el programa o la entidad de origen; una evidencia sin fecha no entra al cálculo y se muestra como tal.

Ejemplo hipotético: un beneficiario tiene una entrega reportada y otra confirmada del mismo tipo de apoyo y periodo, ambas con certeza 1. P = 1 - (1 - 0,6) x (1 - 0,95) = 0,98, es decir 98 %. Con solo la reportada, P = 0,6.

## Cuándo se recalcula

```mermaid
flowchart LR
  A[Registro de beneficiario, flujo A] --> P((Recalcular puntaje))
  B1[Importación guardada, flujo B] --> P
  B2[Coincidencia resuelta, flujo B] --> P
  C[Cambio de estado de una entrega, flujo C] --> P
  P --> L[Lista de candidatos de la jornada]
```

El recálculo es por eventos. El módulo de puntaje no lee las tablas de los otros módulos: recibe eventos ("la entrega X cambió de estado", "la coincidencia Y se confirmó") y guarda su propio cálculo con los motivos y la fecha.

## Reglas

- Es una probabilidad, no un veredicto: ningún umbral excluye a nadie de forma automática.
- Orden: menor probabilidad primero. Junto al puntaje se ven los datos de necesidad (daños, pérdida de inventario) para decidir.
- Cada puntaje muestra sus motivos: qué registros lo suben, de qué fuente y con qué certeza. Las evidencias de la propia entidad se muestran con su detalle. Las de otra entidad se muestran como una sola línea, "evidencia de otra entidad", sin nombrar a la entidad, sin decir qué entregó y sin su archivo, fecha ni factor individual. Las de otra entidad que no cuentan no se muestran, y el puntaje total incluye las evidencias de todas las entidades (regla 5; ADR [0006](../adr/0006-conciliacion-de-registros.md) y [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md)).
- Se guarda con sus motivos y la fecha de cálculo.
- Un puntaje bajo no prueba que alguien no haya recibido; solo indica que no hay evidencia en los datos disponibles.
- Solo lo ven las entidades autorizadas; nunca el público ni los entregadores.

## Criterios de aceptación (resumen)

Cada beneficiario tiene un valor entre 0 y 100 % por tipo de apoyo y periodo; la entidad ve los registros que explican el valor; una entrega de alimentos no cambia el puntaje de herramientas; una entrega confirmada sube el puntaje más que una reportada o una histórica; confirmar o rechazar una coincidencia actualiza el puntaje; un beneficiario con puntaje alto se puede añadir a una jornada sin restricciones; ninguna vista pública ni del entregador muestra puntajes individuales; los motivos que ve una entidad no le dan ningún dato de otra entidad.

## Decisión del equipo (ADR 0007)

La propuesta deja al equipo el método de cálculo, los pesos y la duración del periodo. Lo siguiente lo fijó el equipo:

- La combinación de las evidencias como causas independientes, con la fórmula de arriba (modelo noisy-OR).
- Los pesos iniciales de 0,95 para una entrega confirmada y 0,6 para una reportada.
- El periodo definido por programa, con fecha de inicio y de fin.
- La separación de los motivos de la propia entidad y los de otras, para cumplir la regla 5.
