# ADR-0011: Claude de Anthropic por API para la extracción de campos, con inferencia en Estados Unidos

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

La extracción de campos usa un modelo de lenguaje en dos lugares. En los archivos de las entidades recibe encabezados, valores de catálogo y la forma de cada celda ([ADR 0001](./0001-topologia-y-lenguaje-de-la-api.md)). En el registro del comerciante recibe el texto que escribe o la transcripción de su voz, con nombre, negocio, dirección y afectaciones. Este segundo uso envía más datos personales que el primero. Ningún ADR había elegido el proveedor, su región ni su política de retención, y la evaluación con evidencia que sí se hizo para la voz ([ADR 0005](./0005-transcripcion-de-audio.md)) no cubría el texto.

DELM, la librería de extracción de la API, admite OpenAI, Anthropic, Google y cualquier proveedor que soporte Instructor, y el proveedor se fija al crear el objeto de extracción ([documentación](https://center-for-applied-ai.github.io/delm/)).

Lo que documenta Anthropic, consultado el 2026-12-12:

- En la API directa (`api.anthropic.com`), Anthropic es el encargado del tratamiento de los datos ([retención](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)). Los datos retenidos no se usan para entrenar modelos sin permiso expreso de la organización.
- Sobre la retención de las entradas y salidas hay dos páginas oficiales que no dicen lo mismo. La página de retención de la API afirma que el contenido de la conversación no se retiene por defecto, salvo en los modelos cubiertos (Fable y Mythos 5.x), que exigen 30 días. El artículo del centro de privacidad sobre la retención comercial, actualizado el 1 de julio de 2026, afirma que Anthropic borra entradas y salidas de su servidor en un plazo de 30 días ([retención comercial](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data)). Ese mismo artículo dice que, si los sistemas automáticos de seguridad marcan el contenido, se conserva hasta 2 años.
- La retención cero se pide a ventas y se activa por organización; no está disponible para los modelos cubiertos.
- El parámetro `inference_geo` toma el valor `global` (por defecto, la inferencia puede correr en cualquier geografía) o `us` (solo infraestructura en Estados Unidos). Se fija en cada solicitud o como valor por defecto del espacio de trabajo, y se admite desde Claude 4.6. El lugar donde se guardan los datos en reposo es el geo del espacio de trabajo, y hoy solo existe `us`. La inferencia solo en Estados Unidos cuesta 1,1 veces la tarifa estándar ([residencia de datos](https://platform.claude.com/docs/en/manage-claude/data-residency)).
- Bajo retención cero, la salida estructurada no guarda los prompts ni las respuestas; solo el esquema JSON queda en caché hasta 24 horas desde su último uso ([retención](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)).

## Decisión

1. La extracción es una capacidad con interfaz propia, igual que la transcripción: recibe el texto o los encabezados junto con el esquema esperado y devuelve campos validados. La usan Registro y canales para el registro del comerciante e Ingesta para los archivos. El proveedor y el modelo se eligen por configuración, con el identificador exacto del modelo y sin alias.
2. La implementación inicial es la API de Claude de Anthropic, a través de DELM. El primer issue de extracción fija el modelo después de medir su exactitud con datos ficticios; los candidatos son `claude-sonnet-5-5` y `claude-haiku-5-5`, que admiten `inference_geo`. No se usan los modelos cubiertos, porque no admiten la retención cero que se pedirá antes de un piloto con datos reales.
3. La inferencia corre solo en Estados Unidos. El espacio de trabajo de TRAZA se crea con `allowed_inference_geos` y `default_inference_geo` en `us`, y cada solicitud envía `inference_geo: "us"` si DELM permite pasarlo; si no, rige el valor por defecto del espacio de trabajo. Una prueba de integración con datos ficticios comprueba que el campo `usage.inference_geo` de la respuesta vale `us`, y la auditoría guarda ese valor en cada llamada cuando la librería lo expone, sin contenido.
4. El modelo recibe solo lo que dicen los ADR de cada uso: encabezados, valores de catálogo y forma de las celdas en los archivos; texto o transcripción, después del aviso previo, en el registro. Nunca recibe el documento de identidad, que se pide en un campo propio y lo valida el servidor con reglas. Los esquemas que se envían contienen nombres de campo y valores de catálogo, nunca datos personales, porque el proveedor los guarda en caché hasta 24 horas.
5. Hay un solo aviso previo, antes del primer mensaje del comerciante que se procese. Nombra los dos destinos y sus países: la voz va a Microsoft (Azure AI Speech) y se procesa en Estados Unidos, y el texto y la transcripción van a Anthropic, también con inferencia en Estados Unidos. Dice que TRAZA no guarda el audio y que se puede escribir. El texto se genera desde los proveedores y las regiones configurados. Si la persona rechaza el aviso, completa el formulario campo por campo, sin modelo de lenguaje, y el registro resultante es el mismo.
6. Se conservan los controles de la tabla de datos hacia proveedores de [seguridad y privacidad](../arquitectura/seguridad-y-privacidad.md): la IA propone y una persona confirma; si duda, se abstiene; la salida se valida contra un esquema; el modelo no tiene herramientas de escritura ni de red; el texto de entrada es dato y nunca instrucción. Sin llave, la capacidad queda apagada ([ADR 0003](./0003-configuracion-y-secretos.md)). El límite de presupuesto de DELM acota el gasto.
7. La configuración inicial usa la retención estándar del proveedor. Antes de un piloto con datos reales se solicita retención cero, se confirma por escrito el plazo vigente y el trato del contenido marcado, y un abogado revisa el aviso, el consentimiento y el contrato.

## Alternativas consideradas

- **Inferencia global, que es el valor por defecto de la API:** mejora el rendimiento y la disponibilidad, pero deja sin fijar el país donde se procesa el texto y el aviso no podría nombrarlo.
- **Claude en Microsoft Foundry, con el tipo de despliegue US Data Zone Standard:** mantiene la inferencia en Estados Unidos y permitiría concentrar voz y texto en un solo proveedor ([residencia de datos](https://platform.claude.com/docs/en/manage-claude/data-residency)). No se evaluó su retención ni su costo en este ADR. La interfaz permite pasar a ella sin tocar el motor de registro.
- **Otro proveedor de modelos de lenguaje (OpenAI, Google):** DELM los admite, pero este ADR no los comparó con fuente oficial. La interfaz permite el cambio.
- **Modelo alojado en la VPS:** los datos no saldrían del servidor, pero obliga a dimensionar y operar cómputo para el modelo, y el repositorio no registra la memoria ni el disco de la VPS ([despliegue](../arquitectura/despliegue.md)).
- **Solo reglas y plantillas, sin modelo de lenguaje:** los archivos de las entidades llegan sin plantilla y el registro por chat es texto libre; las reglas no cubren esa variedad.

## Consecuencias

### Positivas
- El aviso previo puede nombrar proveedor y país con respaldo en la documentación del proveedor.
- Estados Unidos figura entre los países con nivel adecuado de protección de la Circular Externa 005 de 2017 de la Superintendencia de Industria y Comercio, según el texto consultado el 2026-12-12 ([circular, copia del normograma de la Cancillería](https://cancilleria.gov.co/normograma/compilacion/docs/circular_superindustria_0005_2017.htm)), igual que el destino de la voz.
- Un solo contrato de datos con el proveedor del modelo, con el compromiso documentado de no entrenar sin permiso.
- La interfaz por capacidad deja cambiar de proveedor o de modelo por configuración.

### Negativas / Trade-offs
- El texto del comerciante, con datos personales, sale del país: es una transmisión internacional que exige aviso previo.
- La inferencia solo en Estados Unidos cuesta 1,1 veces la tarifa estándar, y los límites de tasa se comparten entre geografías ([residencia de datos](https://platform.claude.com/docs/en/manage-claude/data-residency)).
- Con la retención estándar, los datos pueden permanecer hasta 30 días en el servidor del proveedor y hasta 2 años si el contenido queda marcado. Las dos páginas oficiales de retención no coinciden en el valor por defecto, así que el aviso y el abogado parten del plazo mayor.
- TRAZA depende de dos proveedores externos para el registro del comerciante: Microsoft para la voz y Anthropic para el texto.

### Riesgos o acciones de seguimiento
- Comprobar en el primer issue de extracción que DELM permite fijar `inference_geo` por solicitud; si no, la restricción del espacio de trabajo basta, y la prueba de integración la verifica.
- Medir la exactitud de la extracción con datos ficticios antes de fijar el modelo y el umbral de abstención.
- Antes de un piloto con datos reales: solicitar la retención cero a Anthropic, confirmar por escrito el plazo estándar y el trato del contenido marcado, y revisar con un abogado la lista vigente de la SIC y el contrato.
- Los modelos se retiran: la configuración fija el identificador exacto y el equipo revisa los retiros anunciados antes de cada despliegue.
- Mantener la prueba de frontera de seguridad: un archivo con datos reconocibles no debe producir una solicitud con nada más que encabezados, catálogos y formas.
