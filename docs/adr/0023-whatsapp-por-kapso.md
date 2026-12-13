# ADR-0023: WhatsApp por Kapso, elegido con la variable del canal

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** PR de la rama `efrainbr/whatsapp-kapso`

## Contexto

El [ADR 0014](./0014-telegram-como-canal-mensajeria.md) dejó Telegram como canal activo y la Cloud API directa de Meta apagada hasta que Meta apruebe un número propio. Tenemos un número de WhatsApp ya conectado en Kapso (kapso.ai), un servicio que expone la misma Cloud API de Meta detrás de su propia llave y entrega los mensajes entrantes por webhook firmado. Con él, el comerciante puede registrarse por WhatsApp sin esperar la aprobación del número en Meta.

Datos de Kapso que fija este ADR (documentación consultada el 2026-12-13):

- Envío: `POST https://api.kapso.ai/meta/whatsapp/v24.0/{phone_number_id}/messages` con la cabecera `X-API-Key`; el cuerpo es el de la Cloud API de Meta ([enviar texto](https://docs.kapso.ai/docs/whatsapp/send-messages/text.md), [introducción a la API](https://docs.kapso.ai/api/introduction.md)).
- Webhook: firma HMAC-SHA256 en hexadecimal del cuerpo crudo, en `X-Webhook-Signature`; nombre del evento en `X-Webhook-Event`; entregas en lote con `X-Webhook-Batch: true` y el mismo `X-Idempotency-Key` en cada reintento ([seguridad](https://docs.kapso.ai/docs/platform/webhooks/security.md), [eventos](https://docs.kapso.ai/docs/platform/webhooks/message-events.md)).
- Kapso espera un 200 en 10 segundos y reintenta dos veces (a los 10 y a los 40 segundos) ([entrega](https://docs.kapso.ai/docs/platform/webhooks/advanced.md)).
- Una nota de voz se pide con `GET /{media_id}?phone_number_id=…`, que devuelve un `download_url` firmado por 4 minutos, el tamaño y el SHA-256 ([medios](https://docs.kapso.ai/api/meta/whatsapp/media/get-media-url.md)).
- Fuera de la ventana de 24 horas desde el último mensaje de la persona, un texto libre se rechaza; Kapso respondió HTTP 422 con "Cannot send non-template messages outside the 24-hour window" en la prueba del 2026-12-13.

## Decisión

1. **Un adaptador más, el mismo motor.** `src/app/modulos/conversacion/kapso.py` cumple `AdaptadorMensajeria` como Telegram y WhatsApp de Meta. Verifica la firma en tiempo constante, acepta `whatsapp.message.received` suelto o en lote, ignora los eventos de estado y los mensajes salientes, extrae texto o nota de voz con clave de idempotencia `message.id` y responde por `POST /messages`.
2. **Los canales se eligen con una variable.** El canal es `whatsapp` (Kapso es el proveedor) o `telegram`; `ninguno` los apaga. Para usar varios a la vez se separan con coma (`telegram,whatsapp`). `kapso` se conserva como alias técnico. La variable de entorno `TRAZA_CANAL_MENSAJERIA` manda sobre `conversacion.canal_mensajeria` de appsettings.json; en el CD lo fija la variable `CANAL_MENSAJERIA` del Environment.
3. **Kapso es el proveedor; el medio es WhatsApp.** Las conversaciones y los registros quedan con canal `whatsapp`, el mismo que usa la Cloud API directa. No cambia el contrato de registro ni la base.
4. **Respuesta inmediata.** `POST /api/conversacion/kapso/webhook` verifica la firma, responde 200 y procesa el mensaje en segundo plano, porque la extracción con IA puede pasar de los 10 segundos de Kapso. Los errores se registran por tipo, sin teléfono ni texto.
5. **Credenciales como secrets.** `KAPSO_API_KEY`, `KAPSO_PHONE_NUMBER_ID` y `KAPSO_WEBHOOK_SECRET` van como secrets del Environment y entran a `conversacion.kapso` ([ADR 0003](./0003-configuracion-y-secretos.md)); en local se leen de `.env.local`. Sin llave, número o secreto, el canal queda apagado.
6. **Audio solo en memoria, verificado.** La nota de voz se descarga en memoria ([ADR 0005](./0005-transcripcion-de-audio.md)) y se rechaza si su tamaño o su SHA-256 no coinciden con lo que declara Kapso. La transcripción que ofrece Kapso no se usa: la hace Azure AI Speech, como en los otros canales.

7. **Por WhatsApp atiende Don Dato.** Cada mensaje se responde con las ayudas curadas públicas de todas las pantallas ([ADR 0015](./0015-don-dato.md)); si ninguna aplica, el modelo de lenguaje responde con esas ayudas como único contexto, trata de usted, escribe texto plano y dice que no sabe cuando la información no está. Con REGISTRARME la persona pasa al registro por chat y con SALIR vuelve a las preguntas.
8. **Se responde como se pregunta.** Un texto se contesta por escrito. Una nota de voz se transcribe ([ADR 0005](./0005-transcripcion-de-audio.md)) y se contesta por escrito y con la voz de Don Dato (MP3 de Azure AI Speech, subido a WhatsApp por `POST /{phone_number_id}/media`). En el registro las respuestas van solo por escrito, porque pueden llevar datos de la persona. El audio no se guarda en TRAZA.

9. **Aceptación en una línea.** La primera respuesta a cada persona dice: "Al escribir o mandar notas de voz por este chat, usted acepta los términos y el tratamiento de datos de TRAZA." No se muestra el aviso largo de voz, y al entrar al registro por WhatsApp el aviso previo de proveedores se da por aceptado. La aceptación del aviso de tratamiento antes de guardar el registro ([ADR 0019](./0019-aviso-de-tratamiento-antes-del-primer-dato.md)) sigue igual.

## Alternativas consideradas

- **Esperar la aprobación del número propio en Meta:** deja el registro por WhatsApp sin fecha.
- **Reutilizar el adaptador de Meta con otra URL:** la firma (`X-Webhook-Signature` frente a `X-Hub-Signature-256`), el formato del evento y la descarga de medios son distintos; mezclarlos en un adaptador lo vuelve frágil.
- **Agregar `kapso` como canal del registro:** exige cambiar el contrato de registro y una migración, y el dato que importa es el medio (WhatsApp), no el proveedor.

## Consecuencias

### Positivas
- El registro por WhatsApp se enciende o se apaga cambiando una variable, sin desplegar código nuevo.
- El motor, la idempotencia y las reglas de datos son las mismas de Telegram.

### Negativas / Trade-offs
- Kapso queda como intermediario: ve los mensajes que pasan por el número. Es un encargado más del tratamiento y debe constar en el aviso de privacidad.
- La idempotencia y las sesiones de chat siguen en memoria del proceso, como en Telegram; un reinicio de la API las pierde.

### Riesgos o acciones de seguimiento
- El 2026-12-13 Cloudflare devolvió 403 a todas las entregas de Kapso hacia `api.arkoiot.com`, también hacia una ruta inexistente, mientras la misma petición desde un equipo de escritorio llegaba a la API. El canal solo funciona en un Environment cuando Cloudflare deja pasar a Kapso en `/api/conversacion/kapso/webhook`.
- Staging y production comparten `api.arkoiot.com` y Nginx elige staging por el encabezado `Origin`; el webhook de staging se registra en Kapso con `headers: {"Origin": "https://staging.transparencia-1ih.pages.dev"}`.
- Para encender el canal en un Environment hay que cargar los tres secrets, incluir `whatsapp` en `CANAL_MENSAJERIA` (solo o con `telegram`) y registrar el webhook con `python -m app.modulos.conversacion.kapso_webhook --url` seguido de la URL HTTPS de la API. Kapso admite varios webhooks por número; el que ya exista debe revisarse antes.
- Para escribirle primero a una persona, fuera de la ventana de 24 horas, se necesita una plantilla aprobada; este ADR solo cubre responder a quien escribe.
