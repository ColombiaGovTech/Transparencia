# El MVP de TRAZA traza una sola entrega de punta a punta

Basado en la propuesta de MVP de Daniel Ballesteros (diciembre de 2026). Lo que el equipo añadió o cambió respecto de la propuesta se rotula como decisión del equipo, con su ADR.

## El reto

Tras el sismo, comerciantes y vendedores informales de Manizales, Pereira y Cali perdieron puntos de venta, inventario y clientes. Cada ciudad lleva su propio registro de afectados, y las ayudas de alcaldías, Gobierno nacional y privados no se cruzan. Las ayudas existen, pero nadie puede verificar que llegaron.

TRAZA responde a los tres criterios del jurado de la categoría Transparencia:

| Criterio | Qué exige |
|---|---|
| Visible y verificable | Mostrar qué apoyos se entregaron sin exponer datos personales: todo agregado o anonimizado |
| Sin duplicidad, sin olvidados | Evitar entregas repetidas y llegar a quien no ha recibido nada |
| Accesible de verdad | Funcionar en celulares de gama baja, con poca conectividad y para personas con pocas habilidades digitales |

## Los seis pasos del MVP

| Paso | Qué ocurre | Flujo |
|---|---|---|
| Registro | El comerciante se registra por web o chat y recibe su QR | [A](../flujos/a-registro.md) |
| Ingesta | Una entidad sube su Excel o CSV sin adaptarlo a una plantilla | [B](../flujos/b-ingesta-y-conciliacion.md) |
| Conciliación y puntaje | Se detectan posibles coincidencias y se estima la probabilidad de que cada beneficiario ya haya recibido apoyo; una persona decide | [B](../flujos/b-ingesta-y-conciliacion.md), [puntaje](../flujos/puntaje-recepcion-previa.md) |
| Jornada y entrega | La lista llega ordenada por puntaje; se eligen beneficiarios y se asignan entregadores | [C](../flujos/c-jornada-y-entrega.md) |
| Confirmación con QR | Convierte una entrega reportada en una entrega verificada | [C](../flujos/c-jornada-y-entrega.md) |
| Observatorio | Mapa y cifras públicas, agregadas y anonimizadas | [D](../flujos/d-observatorio.md) |

## Alcance

El mayor riesgo es intentar construir a la vez un registro, un ERP de entidades, una plataforma logística, un GPS y un observatorio. El MVP se juzga por un solo criterio: que el recorrido completo funcione en vivo. Nada de la segunda columna entra hasta que la primera esté terminada.

| Imprescindible (MVP demostrable) | Si alcanza el tiempo (diferenciadores) | Después de la hackatón |
|---|---|---|
| 1. Registro web de beneficiarios | Extracción desde PDF y Word | Integraciones reales con varias entidades |
| 2. Registro conversacional con texto y audio, por un canal real: chat web propio y, cuando el número esté aprobado, WhatsApp (ADR [0004](../adr/0004-canal-conversacional.md)) | Ubicación periódica del entregador durante la jornada | Logística avanzada |
| 3. QR único por beneficiario | Notificación de proximidad al comerciante | Gestión de consentimiento y retención de datos |
| 4. Portal de entidades | Capa de cobertura y necesidades en el mapa | Operación offline robusta |
| 5. Importación de CSV y XLSX con mapeo asistido | Panel de auditoría y revisión de coincidencias | Verificación y resolución de controversias |
| 6. Conciliación básica de registros | | Analítica territorial avanzada |
| 7. Puntaje de recepción previa y lista ordenada para las jornadas | | |
| 8. Creación de jornada y asignación de entregadores | | |
| 9. Escaneo de QR y confirmación de entrega | | |
| 10. Observatorio con mapa y métricas | | |

Cada función imprescindible se convierte en un GitHub Issue con sus criterios de aceptación.

## Decisiones técnicas

La propuesta dejó once decisiones al equipo y fijó, para cada una, qué debe cumplir la solución. Todas están tomadas y registradas como ADR; el [índice](../adr/README.md) lleva el estado de cada uno.

| Decisión | Qué debe cumplir | ADR |
|---|---|---|
| Arquitectura | Una sola plataforma con cuatro áreas y datos compartidos, construible por el equipo en el tiempo de la hackatón | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) |
| Frontend y web móvil | Cargar rápido en gama baja con mala conexión; escanear QR con la cámara del celular del entregador | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) |
| Backend y datos | Relaciones entre entidades, consultas geográficas por zona, historial de auditoría y permisos por entidad | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) y [0003](../adr/0003-configuracion-y-secretos.md) |
| Canal conversacional | Registro por texto y audio, y notificaciones | [0004](../adr/0004-canal-conversacional.md) |
| Transcripción de audio | Convertir notas de voz en español colombiano a texto con calidad suficiente para extraer campos | [0005](../adr/0005-transcripcion-de-audio.md) |
| Extracción de documentos | Esquema definido, validación de respuestas, procesamiento por lotes, control de costo y capacidad de retomar | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) y [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) |
| Conciliación | Comparación difusa de nombres, teléfonos y direcciones, con umbrales explicables y revisión humana | [0006](../adr/0006-conciliacion-de-registros.md) |
| Mapas y gráficas | Capas públicas y privadas, agregación por zona, funcionar en celular | [0009](../adr/0009-mapas-y-graficas.md) |
| Actualización en vivo | El mapa operativo y el observatorio reflejan cambios sin recargar a mano | [0010](../adr/0010-actualizacion-en-vivo.md) |
| Cálculo del puntaje | Probabilidad explicable por tipo de apoyo y periodo, con pesos según la certeza de cada evidencia y recálculo con cada evento | [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md) |
| Umbral de anonimización | Mínimo de personas distintas por zona (la propuesta dice registros) para publicar una cifra sin permitir identificar personas | [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md) |

## El demo es una sola historia

Juan, comerciante afectado en Cali, recorre TRAZA en nueve pasos. Si este guion corre de principio a fin, el MVP está listo. Personaje y datos ficticios.

| # | Paso | Qué demuestra |
|---|---|---|
| 1 | Juan se registra por chat y envía un audio explicando los daños de su local | Flujo A con voz |
| 2 | Recibe su perfil y su QR | Flujo A completo |
| 3 | Una fundación sube un Excel; el motor detecta que Juan podría aparecer con un kit de alimentos | Sube su puntaje para alimentos, no el de kits de recuperación |
| 4 | La entidad crea una jornada de kits de recuperación | La lista sale ordenada por puntaje y Juan queda arriba |
| 5 | Asigna un entregador a Juan | El entregador lo ve en su lista |
| 6 | El entregador inicia la ruta | Aparece en el mapa privado de la entidad (diferenciador) |
| 7 | Juan recibe el aviso de proximidad y prepara su QR | Diferenciador |
| 8 | Se escanea el QR y se confirma | La entrega pasa a "confirmada por beneficiario" |
| 9 | El observatorio se actualiza | Suben las ayudas confirmadas y la cobertura de la zona |

Los pasos 6 y 7 son diferenciadores. Si no se construyen, el guion salta del 5 al 8 sin romperse.

El paso 7 usa el canal conversacional. Con el chat web, el aviso de proximidad solo llega si Juan tiene la página abierta; con WhatsApp, cuando el número esté aprobado, le llega por WhatsApp (ADR [0004](../adr/0004-canal-conversacional.md)). El paso 9 se ve en el siguiente corte del observatorio, con un intervalo inicial de 60 segundos (ADR [0010](../adr/0010-actualizacion-en-vivo.md), [flujo D](../flujos/d-observatorio.md)).

## El MVP está terminado cuando

- El guion de Juan corre de punta a punta en vivo, sin pasos simulados en la parte imprescindible.
- Las cuatro áreas funcionan con usuarios y permisos distintos.
- Ninguna vista pública expone datos personales ni coordenadas exactas.
- Ninguna entrega aparece como confirmada sin escaneo de QR.
- La lista de cada jornada sale ordenada por puntaje, cada puntaje muestra sus motivos y ninguno excluye a nadie.
- Cada importación, vinculación y confirmación queda registrada en la auditoría.
- Las vistas del comerciante y del entregador funcionan en un celular de gama baja.
- Las decisiones técnicas que dejó abiertas la propuesta están tomadas y registradas como ADR.
- Los diferenciadores solo se empiezan con lo anterior cumplido.

## Perfil de prueba de gama baja del MVP (issue [05] #13)

Aplica a todas las vistas del comerciante, del entregador y del observatorio. Es la única definición del MVP y los demás issues la referencian.

| Elemento | Valor | Criterio |
|---|---|---|
| Dispositivo de referencia | Android con Chrome; 412 × 823 px a escala 1,75; CPU 4× más lenta | Emulación móvil por defecto de Lighthouse (Moto G Power 2022) |
| Red base | 150 ms RTT y 1.638,4 Kbps de bajada | "Slow 4G" simulada de Lighthouse |
| Red de estrés | 400 ms RTT y 400 Kbps | Perfil de Alex Russell para Android de ~200 USD |
| Peso máximo sin JavaScript | ≤ 100 KB transferidos (HTML, CSS, fuentes e imágenes) | 0,5 s en red base y 2,0 s en red de estrés |
| Peso máximo con JavaScript | ≤ 130 KB de JS transferido y ≤ 170 KB en ruta crítica | Presupuesto de Alex Russell |
| Tiempo en red base | LCP ≤ 2,5 s; INP ≤ 200 ms (mediana de 3 ejecuciones) | Umbral "bueno" de web.dev |
| Tiempo en red de estrés | Primera carga ≤ 5 s; cargas siguientes ≤ 2 s | Presupuesto de Alex Russell |
| Prueba física | Al menos un Android de gama de entrada del equipo (modelo y versión anotados en el PR) | Criterio del equipo |
| Medición | Lighthouse en modo móvil por defecto, mediana de 3 ejecuciones (comando en `README.md`) | Criterio del equipo |

TRAZA une los datos con la operación física de la entrega. Ese es el producto; todo lo demás es soporte.
