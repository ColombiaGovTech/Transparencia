# Estados de una entrega

Reportada no es confirmada. Cada entrega avanza por estos estados y cada cambio queda en su historial. Solo "confirmada por beneficiario" cuenta como verificada en el observatorio.

```mermaid
stateDiagram-v2
  [*] --> Programada: la entidad la incluye en una jornada
  Programada --> Asignada: tiene entregador responsable
  Asignada --> EnCamino: el entregador inicia la ruta
  EnCamino --> Reportada: el entregador dice que entregó
  EnCamino --> Confirmada: escaneo de QR con el beneficiario presente
  Reportada --> Confirmada: escaneo de QR con el beneficiario presente
  Reportada --> Observada: el beneficiario niega o reporta un problema
  Confirmada --> Observada: el beneficiario niega o reporta un problema
  Observada --> [*]: revisión humana
```

| Estado | Significado | Quién lo ve | Peso en el puntaje | Cuenta como verificada |
|---|---|---|---|---|
| Programada | La entidad la incluyó en una jornada | Entidad | No suma | No |
| Asignada | Tiene un entregador responsable | Entidad y entregador | No suma | No |
| En camino | El entregador inició la ruta | Entidad y entregador | No suma | No |
| Reportada como entregada | El entregador dice que entregó | Entidad y entregador | Medio | No |
| Confirmada por beneficiario | Se completó la confirmación con QR | Todos; en lo público, solo agregada | Alto | Sí |
| Observada | El beneficiario niega la entrega o reporta un problema; requiere revisión humana | Entidad | No suma mientras se revisa | No |

Los pesos numéricos iniciales de cada estado están en [puntaje-recepcion-previa.md](./puntaje-recepcion-previa.md).

Fallida no figura entre los estados de la entrega ni tiene transición propia. Las entregas fallidas son una vista de la capa operativa del [flujo D](./d-observatorio.md) que reúne las observadas o canceladas.

Decisión del equipo (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) y [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md)): la propuesta solo separa la información operativa, para la entidad, de lo confirmado. La columna "Quién lo ve" y los pesos numéricos iniciales los añadió el equipo, y los permisos por fila hacen cumplir la primera.

## Reglas de transición

- Ningún estado salta a "confirmada" sin un escaneo de QR válido para esa entrega.
- Tras un escaneo válido, la aceptación puede venir de la sesión del entregador o de la sesión del propio beneficiario en "Mis apoyos" dentro de la ventana de vigencia (10 minutos por omisión, #25); en ambos casos queda registrada la sesión que aceptó (`sesion_aceptacion`) en el historial y en la bitácora. Si la entrega pasa a "observada" mientras está pendiente, la aceptación se rechaza ("Esta entrega está en revisión").
- Una transición no se sobrescribe: se agrega un evento nuevo al historial. Ese historial no se borra (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)).
- La confirmación alternativa sin QR no lleva a "confirmada": deja la entrega "reportada", en revisión, con el motivo y la nota en el historial (`origen` "confirmación alternativa"). "Reportada" no es un estado final: la persona la confirma después con su QR (reportada → confirmada). La entidad ve las reportadas en su lista para revisarlas.
- Solo vale el QR opaco real del beneficiario. Un código revocado, desconocido o de la lógica simulada de `identidad` recibe el mismo rechazo y queda en la auditoría.
- Repetir la misma petición de cambio de estado no agrega un segundo evento (flujo C, regla de idempotencia).
- La propuesta lista los estados en orden. Permitir confirmar desde "en camino" sin pasar por "reportada" es una inferencia de este documento, igual que las cancelaciones y la resolución de una entrega observada: las tres se definen en el issue del flujo C.

## Módulos que toca

Jornadas y entregas (estados e historial), Puntaje (peso por estado, por evento), Observatorio (solo cuenta las confirmadas), Auditoría.
