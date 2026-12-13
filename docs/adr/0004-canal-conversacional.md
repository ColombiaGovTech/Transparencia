# ADR-0004: Chat web propio en el MVP y adaptador de WhatsApp por webhook

- **Estado:** Aceptado, reemplazado en parte por [ADR-0014](./0014-telegram-como-canal-mensajeria.md)
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

El flujo A pide registrar al comerciante por chat, con texto o nota de voz, y con el mismo resultado que el formulario web. TRAZA también debe notificarle estados y avisos de proximidad. El canal real de WhatsApp exige un número aprobado por Meta, un trámite fuera del control del equipo: si el MVP depende de él, el flujo A puede quedar sin canal el día de la demostración. Además, la lógica de registro (extraer campos, preguntar solo lo que falta, mostrar un resumen que el comerciante confirma) debe existir una sola vez para que todos los canales produzcan el mismo registro.

La documentación oficial de WhatsApp Cloud API, consultada el 2026-12-12, establece:

- Una ubicación entrante es un mensaje `location` con latitud, longitud y, si existen, nombre, dirección y URL (esta última suele venir solo en ubicaciones de negocios); `from` puede faltar ([ubicación](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/location/)). La solicitud de ubicación usa un botón y se responde con el mismo tipo ([solicitud](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/location-request-messages/)). Ninguna de las dos describe ubicación en vivo, y la lista de mensajes no admitidos incluye `location` sin precisar la variante ([no admitidos](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/unsupported.md)). La ubicación en vivo queda sin verificar y no se usa.
- Meta reintenta las entregas fallidas hasta por 7 días y puede duplicar notificaciones ([webhooks](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/overview.md)). El cuerpo lleva firma HMAC-SHA256 en `X-Hub-Signature-256` y el servidor necesita un certificado TLS válido ([endpoint](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint.md)).
- Sin plantilla solo se escribe dentro de una ventana de 24 horas que abre cada mensaje del usuario ([ventana](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages.md)).
- La nota de voz llega como `audio/ogg; codecs=opus` y se descarga con el token en una dirección que vence a los 5 minutos ([audio](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/audio.md), [medios](https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media.md)).
- La política exige consentimiento previo y prohíbe pedir números de documentos de identificación personal ([política](https://whatsappbusiness.com/es-la/policy/)).

## Decisión

1. El módulo Registro y canales expone un motor de conversación único. Recibe un mensaje normalizado (texto, audio o ubicación puntual, con su identificador) y responde. Cada canal es un adaptador.
2. El MVP usa un chat web propio sobre ese motor, servido por la plataforma privada. Es un canal de TRAZA con la misma lógica de registro que los demás.
3. El adaptador de WhatsApp Cloud API, la API oficial de Meta, entra por un webhook de la API y se activa por configuración cuando el número esté aprobado. Sin esa configuración queda apagado y la aplicación sigue funcionando ([ADR 0003](./0003-configuracion-y-secretos.md)).
4. El webhook verifica la firma sobre el cuerpo sin procesar, guarda `messages[].id` con una restricción de unicidad en la base y responde 200. Un mensaje repetido no se procesa de nuevo. No supone que llegue el teléfono.
5. WhatsApp no pide el documento de identidad. Si el registro lo necesita, se captura en el formulario web o en el chat web.
6. El canal recibe el registro del comerciante (texto, audio y la ubicación puntual de su negocio) y, fuera de él, solo notifica. La ubicación del entregador va por su web móvil, con permiso explícito. Fuera de la ventana de 24 horas se usan plantillas aprobadas, sin datos personales y con consentimiento del comerciante.

## Alternativas consideradas

- **Un canal de prueba aparte del motor:** duplica la lógica de conversación y oculta los fallos que solo aparecen con un canal real.
- **WhatsApp como único canal desde el inicio:** deja el flujo A sujeto a la aprobación del número y no permite pedir el documento.
- **Ubicación en vivo del entregador por WhatsApp:** la documentación no la describe. La web móvil deja el permiso y su apagado bajo control de TRAZA.

## Consecuencias

### Positivas
- La demostración no depende de la aprobación de Meta.
- Una sola lógica de registro, con las mismas pruebas para todos los canales.
- Los reintentos del webhook no duplican registros.

### Negativas / Trade-offs
- El chat web obliga al comerciante a abrir una página en vez de escribir donde ya conversa.
- Sin el número aprobado, el aviso de proximidad (paso 7 del guion de la demostración) solo llega si el comerciante tiene abierta la página del chat web. Ese diferenciador depende de la aprobación del número de WhatsApp.
- El adaptador, la firma y las plantillas exigen mantenimiento, y Meta fija tarifas para los mensajes de negocio ([precios](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/non-template-messages.md)).

### Riesgos o acciones de seguimiento
- Con el número aprobado, probar qué llega cuando un usuario comparte ubicación en vivo. Mientras tanto, el adaptador ignora los tipos que no admite.
- Antes de un piloto con datos reales, el aviso de privacidad informa que los mensajes transitan por Meta y el consentimiento para notificar se registra por comerciante.
- La política de WhatsApp puede cambiar y condiciona los campos que el registro por chat puede pedir.
