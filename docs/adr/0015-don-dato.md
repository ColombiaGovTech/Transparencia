# ADR-0015: Don Dato responde con ayudas curadas y un modelo de lenguaje como respaldo, sin actuar por la persona

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #121

## Contexto

El flujo de TRAZA pide un asistente de voz y texto, abajo a la derecha, para el negocio afectado y para la ciudadanía. Con el negocio ayuda a registrarse, explica el estado de su entrega y lo lleva a reportar; con la ciudadanía explica en palabras simples qué muestran las cifras y el mapa. Trata a la persona de usted, nunca muestra datos de otra persona y no aparece en las pantallas del entregador. Si la persona usa la voz, antes se le dice qué proveedor recibe el audio y por cuánto tiempo, y hablar es opcional. Solo lee lo que cada usuario ya puede ver.

Las reglas del proyecto pesan sobre esa ayuda: ningún modelo recibe documento, nombre ni teléfono (regla 5), la IA propone y una persona confirma, y nada público es personal. El canal conversacional ya tiene una interfaz de transcripción en memoria ([ADR 0005](./0005-transcripcion-de-audio.md)) y un filtro que retira documento, teléfono y clave. El módulo de ofertas se construye en paralelo y expone un contrato de dos funciones.

## Decisión

1. Don Dato es el módulo `asistente`. Recibe un mensaje normalizado (texto y pantalla) y devuelve una respuesta; no depende del canal, para que un adaptador como el de Telegram pueda usarlo después ([ADR 0004](./0004-canal-conversacional.md)). Atiende al negocio afectado (rol comerciante) y al visitante sin sesión. Al entregador y a la entidad no los atiende, y la interfaz no lo muestra en sus pantallas.
2. Las respuestas salen primero de ayudas curadas por pantalla, elegidas por reglas de palabras. Cada respuesta nombra su fuente. Si ninguna ayuda coincide, Don Dato puede usar el mismo proveedor de lenguaje del chat (ADR 0011) con el texto ya filtrado, para responder dudas de uso que no estén en el texto curado. El modelo no crea ni cambia datos, no recibe audio y debe decir que no sabe antes que inventar. Sin llave, o si el proveedor falla, Don Dato lo dice y sugiere preguntas. La pregunta libre se envía a Anthropic, que la procesa en Estados Unidos; el filtro retira documento, celular y clave, y el aviso de voz se mantiene antes de cualquier audio.
3. El estado de la entrega se lee con `entregas.mis_apoyos`, la misma lectura de Mis apoyos: solo lo propio y sin puntajes.
4. Antes de procesar, el texto pasa por el filtro del módulo `conversacion`: documento, celular y clave se retiran. En una nota de voz el filtro se aplica al texto transcrito, no al audio, que llega completo al proveedor de transcripción; por eso el aviso previo pide no decir esos datos en la nota. Don Dato no guarda la conversación.
5. La nota de voz usa la transcripción del ADR 0005, por el contrato de `conversacion`, con el audio solo en memoria. Antes de la primera grabación Don Dato dice qué proveedor recibe el audio, dónde se procesa y que no lo conserva después de transcribirlo, y la persona elige entre hablar o escribir. Sin llave del proveedor, el micrófono no aparece.
6. Don Dato habla con la voz neuronal `es-CO-GonzaloNeural` de Azure AI Speech (hombre, español de Colombia, [voces es-CO](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support?tabs=tts), consultado el 2026-12-13), con la misma llave y región de la transcripción. La API recibe solo la pantalla y el tema, y sintetiza el texto curado de esa ayuda: lo que viene de la persona (sus entregas, sus ofertas posibles) queda escrito y no sale hacia el proveedor. Microsoft no retiene el texto de la síntesis en tiempo real ([privacidad](https://learn.microsoft.com/en-us/azure/foundry/responsible-ai/speech-service/text-to-speech/data-privacy-security)). El audio de cada texto curado se guarda en memoria del proceso para no pedirlo dos veces. Sin llave, o si falla, lee la síntesis del navegador con preferencia por voces locales, y lo privado solo con esas.
7. Las ofertas llegan por un puerto con la firma del contrato de `oferta` (`listar_ofertas`, `ofertas_posibles_para`), inyectado al arrancar desde el contrato del módulo de ofertas ([ADR 0016](./0016-catalogo-de-oferta-y-cruce-por-reglas.md)). Las pruebas usan un doble con ofertas ficticias. Una oferta que cruza con el negocio se muestra como "posible", con sus motivos, y la entidad confirma antes de avisar.
8. Don Dato no crea, cambia ni anula datos. Puede proponer ir a otra pantalla con un botón que la persona toca.

## Alternativas consideradas

- **Responder siempre con un modelo de lenguaje:** da más variedad, pero envía toda pregunta a un tercero y hace más difícil validar que no invente. Se usa solo como respaldo cuando ninguna ayuda curada coincide; el texto curado sigue siendo la primera respuesta y la fuente verificable.
- **Sintetizar la respuesta completa con el proveedor:** leería también las entregas y ofertas de la persona, que saldrían de TRAZA. Se sintetiza solo el texto curado.
- **Ayuda dentro del módulo `conversacion`:** mezcla el registro con la ayuda y choca con el adaptador de Telegram en curso.
- **Que Don Dato ejecute acciones (postular, confirmar, reportar):** contradice la regla de que una persona confirma.

## Consecuencias

### Positivas
- Ninguna pregunta sale de TRAZA salvo la nota de voz, y esa con aviso y por decisión de la persona. Hacia la voz de salida solo sale texto curado.
- Cada respuesta se puede auditar contra el texto curado de su pantalla.
- Las preguntas de uso que no están en el texto curado también reciben una respuesta breve, sin ampliar a mano cada pantalla.
- Las ofertas llegan solo por el contrato del módulo de ofertas; las pruebas lo reemplazan con un doble.

### Negativas / Trade-offs
- Las preguntas fuera de lo curado no tienen respuesta; hay que mantener los textos cuando cambia una pantalla.
- La pregunta libre sale hacia Anthropic; el filtro retira documento, celular y clave, pero el texto puede incluir un nombre. Se mantiene solo para ayuda de uso y datos ficticios hasta la revisión de privacidad para datos reales.
- La calidad de la voz depende del navegador y del equipo de cada persona; sin voces locales, las respuestas privadas quedan solo escritas.

### Riesgos o acciones de seguimiento
- Cuando se fusione el adaptador de Telegram, evaluar si Don Dato atiende también por ese canal.
- Contar las preguntas sin respuesta por pantalla, sin guardar su texto, para ampliar las ayudas.
- Medir las respuestas libres y revisar que no inventen datos, montos, fechas ni prometan apoyos.
