# ADR-0005: Transcripción de voz con una interfaz por capacidad y Azure AI Speech

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

El flujo A acepta notas de voz en español colombiano y exige el mismo registro que su versión escrita. La voz identifica a una persona y su contenido puede traer datos personales: el audio no debe quedar guardado en TRAZA ni en el proveedor, y el comerciante debe saber adónde viaja. La transcripción es una sugerencia (regla 1) que el comerciante corrige en el resumen. WhatsApp entrega la nota como `audio/ogg; codecs=opus` ([ADR 0004](./0004-canal-conversacional.md)). Los modelos cambian rápido: OpenAI cierra `gpt-4o-transcribe`, `gpt-4o-mini-transcribe` y `whisper-1` el 26 de febrero de 2027 ([guía](https://developers.openai.com/api/docs/guides/speech-to-text)), así que el proveedor va detrás de una interfaz.

Comparación con la documentación oficial, consultada el 2026-12-12:

| | Azure AI Speech, transcripción rápida | OpenAI gpt-transcribe | Google Cloud Speech-to-Text |
|---|---|---|---|
| Español colombiano | `es-CO` ([idiomas](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support?tabs=stt)) | Idioma `es`, sin variante regional | `es-CO` solo en modelos de telefonía ([idiomas](https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages)) |
| Retención | No guarda audio ni transcripción y procesa en la región o la zona de datos del recurso ([privacidad](https://learn.microsoft.com/en-us/azure/ai-foundry/responsible-ai/speech-service/speech-to-text/data-privacy-security)) | Sin retención por abuso en este endpoint, apto para retención cero ([datos](https://developers.openai.com/api/docs/guides/your-data)) | No registra salvo que se active ([registro](https://docs.cloud.google.com/speech-to-text/docs/data-logging)) |
| Ogg y Opus | Sí ([formatos](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/fast-transcription-create)) | `ogg`; Opus no se menciona | Sin verificar |
| Costo | 0,36 USD por hora a precio de lista (0,006 por minuto). La misma API de precios lista un medidor promocional de 0,10 USD por hora desde 2026-09-01; sin verificar si aplica ni hasta cuándo ([precios](https://prices.azure.com/api/retail/prices)) | 0,0045 USD por minuto ([modelo](https://developers.openai.com/api/docs/models/gpt-transcribe)) | Sin verificar |

Ninguna fuente consultada publica el error de transcripción en español colombiano; el índice de Artificial Analysis no lo desglosa por idioma ([índice](https://artificialanalysis.ai/speech-to-text)). La elección se apoya en localización, retención, país de procesamiento y costo.

## Decisión

1. La transcripción es una interfaz del módulo Registro y canales: recibe el audio en bytes, su tipo MIME y la localización, y devuelve texto. El proveedor se elige por configuración.
2. La implementación inicial es Azure AI Speech con su API de transcripción rápida, `locales` fijado en `es-CO` (el modelo multilingüe de esa API no lo incluye) y el recurso en la región East US 2 (`eastus2`), que admite transcripción rápida ([regiones](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/regions)). La región se elige por el país de procesamiento antes que por la cercanía: Estados Unidos figura entre los países con nivel adecuado de protección de la Circular Externa 005 de 2017 de la Superintendencia de Industria y Comercio y Brasil no figura ([texto de la circular, copia del normograma de la Cancillería](https://cancilleria.gov.co/normograma/compilacion/docs/circular_superindustria_0005_2017.htm), consultado el 2026-12-12).
3. El audio pasa por memoria: se descarga al recibirlo, se envía al proveedor y se descarta, sin escribirlo en disco, base de datos ni registros. Se guarda el texto como mensaje de la conversación y, en la auditoría, el hecho de la transcripción (proveedor y duración) sin contenido.
4. Antes de la primera nota de voz, el aviso dice que la voz se envía a Microsoft (Azure AI Speech) y se procesa en Estados Unidos, que la transcripción y el texto del registro se envían a Anthropic, también en Estados Unidos, que TRAZA no guarda el audio y que se puede escribir. Es el aviso único que define el [ADR 0011](./0011-modelo-de-lenguaje-para-la-extraccion.md), con los dos destinos y los dos países; su texto se genera desde los proveedores y las regiones configurados.
5. Escribir siempre es una alternativa. Si la persona rechaza el aviso, falta la llave o el proveedor falla tras reintentos con espera creciente, el motor pide el dato por texto. Sin llave, la capacidad queda apagada ([ADR 0003](./0003-configuracion-y-secretos.md)).
6. El reemplazo previsto es `gpt-transcribe` de OpenAI, detrás de la misma interfaz.

## Alternativas consideradas

- **Azure AI Speech en Brazil South:** admite transcripción rápida y tiene la misma tarifa de lista, pero Brasil no figura en la lista de nivel adecuado de la SIC. Estados Unidos sí, y East US 2 ofrece la misma capacidad, así que la voz no necesita justificar un destino fuera de la lista.
- **OpenAI gpt-transcribe:** cuesta menos por minuto a precio de lista de Azure y no retiene audio en ese endpoint, pero solo permite indicar el idioma y su página no fija la región de procesamiento. Queda como reemplazo.
- **Google Cloud Speech-to-Text:** `es-CO` existe solo en modelos de telefonía y Chirp 3 no lo lista.
- **Modelo de voz propio en la VPS:** el audio no saldría del servidor, pero obliga a dimensionar y operar cómputo para el modelo.
- **Modelo multimodal que devuelve los campos desde el audio:** elimina el texto intermedio que el comerciante revisa y la auditoría conserva.

## Consecuencias

### Positivas
- La voz no queda almacenada en TRAZA ni, según la documentación del proveedor, en el servicio.
- La localización colombiana es explícita y la nota de WhatsApp se envía sin conversión.
- Mil minutos de audio cuestan 6 USD a precio de lista (0,36 USD por hora); con el medidor promocional de 0,10 USD por hora, si aplica, serían 1,67 USD.

### Negativas / Trade-offs
- La voz sale del país hacia Estados Unidos: es una transmisión internacional de datos personales que exige aviso previo, aunque el destino figura en la lista de la circular consultada. La lista vigente la confirma el abogado.
- A precio de lista, el minuto cuesta 0,006 USD frente a 0,0045 USD de la alternativa. Si el medidor promocional de 0,10 USD por hora aplica, el minuto cuesta 0,0017 USD y la comparación se invierte; la página oficial de precios de Azure no describe esa promoción, así que no se sabe si aplica ni hasta cuándo.

### Riesgos o acciones de seguimiento
- Sin medición pública de error en español colombiano, el equipo mide la tasa de error por palabra de ambas implementaciones con audios ficticios grabados por él y fija en el issue el umbral de aceptación. Si Azure no lo alcanza, se cambia de implementación sin tocar el motor.
- El identificador de un medio recibido por webhook vence a los 7 días ([medios](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media.md)); la descarga inmediata de la decisión 3 lo cubre.
- Antes de un piloto con datos reales, un abogado revisa el aviso, el consentimiento y la transmisión internacional de la voz y del texto.
- Confirmar con Microsoft si el medidor promocional aplica y por cuánto tiempo antes de fijar el costo del piloto.
