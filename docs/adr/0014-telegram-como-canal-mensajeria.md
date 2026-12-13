# ADR-0014: Telegram Bot API como canal vigente y selección por configuración sobre el mismo motor

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #97

## Contexto

El [ADR-0004](./0004-canal-conversacional.md) definió un motor de conversación único con adaptadores por canal y eligió inicialmente WhatsApp Cloud API para mensajería externa. Sin embargo, WhatsApp exige verificación de negocio, aprobación de número, plantillas aprobadas fuera de la ventana de 24 horas y costos por mensaje; además, para probar en local exige siempre exponer un túnel HTTPS público hacia un webhook.

**Telegram Bot API** permite crear un bot real en minutos con `@BotFather` sin aprobaciones de terceros ni costo por mensaje, funciona con cualquier celular sin límites de sandbox, soporta texto, notas de voz (`audio/ogg` procesables en memoria por Azure AI Speech) y ubicación puntual, y permite **long polling (`getUpdates`) en desarrollo local sin túnel** mientras usa **webhook HTTPS con cabecera secreta** en staging y producción.

Al mismo tiempo, en Colombia WhatsApp sigue siendo el canal con mayor alcance masivo: conviene **conservar `whatsapp.py` listo y apagado por configuración**, de modo que cuando Meta apruebe el número de WhatsApp Business pueda activarse con un cambio de configuración en `appsettings.json`, sin tocar código.

## Decisión

Complementar y reemplazar parcialmente el punto 3 del [ADR-0004](./0004-canal-conversacional.md) adoptando **Telegram Bot API como canal vigente** y conservando **WhatsApp Cloud API como adaptador apagado por configuración** detrás del mismo contrato (`AdaptadorMensajeria` en `conversacion/canal_mensajeria.py`):

1. **Selección por configuración (`conversacion.canal_mensajeria`):** `appsettings.json` define el canal externo activo (`"telegram"` por defecto, `"whatsapp"` cuando el número esté aprobado, o `"ninguno"` para apagar ambos). El adaptador no seleccionado permanece apagado (`503`) sin necesidad de cambiar código.
2. **Contrato único sobre el motor:** tanto `AdaptadorTelegram` (`telegram.py`) como `AdaptadorWhatsApp` (`whatsapp.py`) implementan el protocolo `AdaptadorMensajeria` (verificación de autenticidad, extracción normalizada de `MensajeEntrante`, idempotencia por identificador de evento y despacho por el mismo motor conversacional). Una prueba de contrato verifica que ambos adaptadores cumplen el mismo comportamiento.
3. **Telegram (canal vigente):**
   - En staging/producción, `POST /api/conversacion/telegram/webhook` verifica `X-Telegram-Bot-Api-Secret-Token` en tiempo constante (`hmac.compare_digest`), aplica idempotencia por `update_id` y responde con `sendMessage`.
   - En desarrollo local (`environment == "local"` y `conversacion.telegram.polling == true`), el adaptador puede recibir actualizaciones mediante long polling (`getUpdates`) sin túnel HTTPS. Fuera de `local`, el polling queda deshabilitado.
   - Si llega una nota de voz (`voice`), el audio `audio/ogg` se descarga únicamente en memoria (respetando el tope del [ADR-0005](./0005-transcripcion-de-audio.md), sin escribir a disco) y pasa al motor conversacional.
4. **WhatsApp Cloud API (conservado, apagado por configuración):** `src/app/modulos/conversacion/whatsapp.py` y las rutas `GET/POST /api/conversacion/whatsapp/webhook` (verificación `verify_token` y firma HMAC-SHA256 `X-Hub-Signature-256`) permanecen en el repositorio y quedan apagadas mientras `canal_mensajeria` sea `"telegram"` o falten sus secrets. Volver a WhatsApp exige solo cambiar `conversacion.canal_mensajeria` a `"whatsapp"` y cargar sus secrets en el Environment.
5. **Configuración y secretos ([ADR-0003](./0003-configuracion-y-secretos.md)):** las credenciales viven en `conversacion.telegram` y `conversacion.whatsapp` dentro de `appsettings.json` (inyectadas como secrets del GitHub Environment en despliegues y opcionalmente vía `.env.local` ignorado por git y Docker en local). Sin credenciales reales, ambos canales quedan apagados y el resto de TRAZA sigue operando.
6. **Reglas conservadas:** se mantienen intactos el motor conversacional único, el chat web propio en el MVP, el consentimiento previo del comerciante y la política de no incluir datos personales ni montos en avisos.

## Alternativas consideradas

- **Eliminar `whatsapp.py` por completo:** simplifica temporalmente el repositorio, pero obliga a reescribir el adaptador y su webhook cuando Meta apruebe el número oficial de WhatsApp Business.
- **Mantener solo WhatsApp Cloud API sin Telegram:** deja la demostración y las pruebas locales bloqueadas por el trámite de aprobación de Meta y el requisito de túnel HTTPS.
- **WhatsApp vía Twilio:** ofrece sandbox temporal, pero limita pruebas a usuarios que envíen código `join`, suma comisión por mensaje y mantiene en local la dependencia de webhook público.

## Consecuencias

### Positivas
- Canal real operativo de inmediato con Telegram para demostraciones y pruebas locales sin túnel.
- Retorno a WhatsApp Cloud API mediante cambio de configuración en `appsettings.json`, sin despliegues de código nuevo.
- Contrato común verificado por pruebas automáticas entre ambos adaptadores sobre el mismo motor.

### Negativas / Trade-offs
- Mantener dos adaptadores en `conversacion/` exige conservar las pruebas de ambos al evolucionar el motor.

### Riesgos o acciones de seguimiento
- Antes de un piloto con datos reales, el aviso de privacidad debe nombrar el proveedor activo (Telegram o Meta) y el mapeo de sesiones por remitente (hoy en memoria) debe persistirse en PostgreSQL (issue #12).
- En staging/producción con Telegram activo, registrar el webhook con `setWebhook` incluyendo `secret_token` y mantener `polling` en `false`.
