# ADR-0014: Telegram Bot API como canal de mensajería conversacional

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #97

## Contexto

El [ADR-0004](./0004-canal-conversacional.md) definió un motor de conversación único con adaptadores por canal y eligió inicialmente WhatsApp Cloud API para mensajería externa. Sin embargo, WhatsApp (tanto directo en Meta como vía intermediarios como Twilio) exige verificación de negocio, aprobación de número, plantillas aprobadas fuera de la ventana de 24 horas y costos por mensaje; además, para probar en local exige siempre exponer un túnel HTTPS público hacia un webhook.

**Telegram Bot API** permite crear un bot real en minutos con `@BotFather` sin aprobaciones de terceros ni costo por mensaje, funciona con cualquier número sin límites de sandbox, soporta texto, notas de voz (`audio/ogg` procesables en memoria por Azure AI Speech) y ubicación puntual, y permite **long polling (`getUpdates`) en desarrollo local sin túnel** mientras usa **webhook HTTPS con cabecera secreta** en staging y producción.

## Decisión

Reemplazar parcialmente el punto 3 del [ADR-0004](./0004-canal-conversacional.md) para que el adaptador de mensajería utilice **Telegram Bot API** en lugar de WhatsApp:

1. **Webhook en staging/producción (`POST /api/conversacion/telegram/webhook`):** verifica la cabecera `X-Telegram-Bot-Api-Secret-Token` en tiempo constante (`hmac.compare_digest`) contra el secreto configurado, usa `update_id` como clave de idempotencia y responde `200 OK` enviando la contestación al usuario mediante `sendMessage`.
2. **Long polling solo en desarrollo local (`getUpdates`):** cuando `environment` es `local` y `conversacion.telegram.polling` es `true`, el adaptador puede recibir mensajes reales desde Telegram sin exponer un túnel HTTPS. Fuera de `local`, el polling queda deshabilitado.
3. **Notas de voz en memoria:** si llega un mensaje `voice`, el adaptador obtiene la ruta temporal con `getFile`, descarga el audio `audio/ogg` únicamente en memoria (respetando el tope de tamaño del [ADR-0005](./0005-transcripcion-de-audio.md), sin escribir a disco) y lo entrega al motor conversacional.
4. **Configuración y secretos ([ADR-0003](./0003-configuracion-y-secretos.md)):** las credenciales viven en `conversacion.telegram` dentro de `appsettings.json` (`bot_token`, `webhook_secret`, `polling`), inyectadas como secrets del GitHub Environment en despliegues y opcionalmente desde `.env.local` (ignorado por git y Docker) en desarrollo local. Sin `bot_token`, el canal queda apagado y el resto de TRAZA sigue operando.
5. **Reglas conservadas:** se mantienen intactos el motor conversacional único, el chat web propio en el MVP, el consentimiento previo del comerciante y la política de no incluir datos personales ni montos en avisos.

## Alternativas consideradas

- **WhatsApp Cloud API directa (Meta):** requiere verificación de negocio, número aprobado, plantillas y túnel HTTPS obligatorio incluso para pruebas locales.
- **WhatsApp vía Twilio:** facilita un sandbox temporal, pero limita pruebas a usuarios que envíen código `join`, cobra recargo por mensaje y en producción mantiene los mismos trámites de Meta y el requisito de webhook público en local.

## Consecuencias

### Positivas
- Canal real operativo de inmediato para cualquier usuario de Telegram, sin costo ni aprobaciones externas.
- Pruebas locales directas desde el celular sin abrir túneles ni configurar webhooks.
- Integración nativa con notas de voz en formato OGG/Opus (compatible con Azure AI Speech) usando solo librería estándar de Python.

### Negativas / Trade-offs
- En Colombia WhatsApp tiene mayor penetración que Telegram; si en una fase posterior se aprueba una cuenta oficial de WhatsApp Business, bastará añadir un nuevo adaptador sobre el mismo motor conversacional.

### Riesgos o acciones de seguimiento
- Antes de un piloto con datos reales, el aviso de privacidad debe informar que los mensajes de ese canal transitan por Telegram, y el mapeo de sesiones por `chat_id` (hoy en memoria) debe persistirse en PostgreSQL (issue #12).
- En staging/producción, registrar el webhook con `setWebhook` incluyendo `secret_token` y verificar que `polling` permanezca en `false`.
