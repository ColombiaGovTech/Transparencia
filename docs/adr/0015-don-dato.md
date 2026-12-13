# ADR-0015: Don Dato responde con ayudas curadas por pantalla, sin modelo de lenguaje y sin actuar por la persona

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #<num>

## Contexto

El flujo de TRAZA pide un asistente de voz y texto, abajo a la derecha, para el negocio afectado y para la ciudadanía. Con el negocio ayuda a registrarse, explica el estado de su entrega y lo lleva a reportar; con la ciudadanía explica en palabras simples qué muestran las cifras y el mapa. Trata a la persona de usted, nunca muestra datos de otra persona y no aparece en las pantallas del entregador. Si la persona usa la voz, antes se le dice qué proveedor recibe el audio y por cuánto tiempo, y hablar es opcional. Solo lee lo que cada usuario ya puede ver.

Las reglas del proyecto pesan sobre esa ayuda: ningún modelo recibe documento, nombre ni teléfono (regla 5), la IA propone y una persona confirma, y nada público es personal. El canal conversacional ya tiene una interfaz de transcripción en memoria ([ADR 0005](./0005-transcripcion-de-audio.md)) y un filtro que retira documento, teléfono y clave. El módulo de ofertas se construye en paralelo y expone un contrato de dos funciones.

## Decisión

1. Don Dato es el módulo `asistente`. Recibe un mensaje normalizado (texto y pantalla) y devuelve una respuesta; no depende del canal, para que un adaptador como el de Telegram pueda usarlo después ([ADR 0004](./0004-canal-conversacional.md)). Atiende al negocio afectado (rol comerciante) y al visitante sin sesión. Al entregador y a la entidad no los atiende, y la interfaz no lo muestra en sus pantallas.
2. Las respuestas salen de ayudas curadas por pantalla, elegidas por reglas de palabras. Cada respuesta nombra su fuente. Si ninguna ayuda coincide, Don Dato lo dice y sugiere preguntas; no improvisa. Esta versión no usa modelo de lenguaje.
3. El estado de la entrega se lee con `entregas.mis_apoyos`, la misma lectura de Mis apoyos: solo lo propio y sin puntajes.
4. Antes de procesar, el texto pasa por el filtro del módulo `conversacion`: documento, celular y clave se retiran. Don Dato no guarda la conversación.
5. La nota de voz usa la transcripción del ADR 0005, por el contrato de `conversacion`, con el audio solo en memoria. Antes de la primera grabación Don Dato dice qué proveedor recibe el audio, dónde se procesa y que no lo conserva después de transcribirlo, y la persona elige entre hablar o escribir. Sin llave del proveedor, el micrófono no aparece.
6. La respuesta hablada usa la síntesis de voz del navegador, con preferencia por las voces que corren en el equipo. Las respuestas sobre el negocio o la entrega de la persona solo se leen con esas voces locales.
7. Las ofertas llegan por un puerto con la firma del contrato de `oferta` (`listar_ofertas`, `ofertas_posibles_para`), inyectado al arrancar. Mientras `oferta` no esté en `main`, el puerto usa un doble de prueba con ofertas ficticias. Una oferta que cruza con el negocio se muestra como "posible", con sus motivos, y la entidad confirma antes de avisar.
8. Don Dato no crea, cambia ni anula datos. Puede proponer ir a otra pantalla con un botón que la persona toca.

## Alternativas consideradas

- **Respuestas redactadas por un modelo de lenguaje:** dan más variedad, pero exigen enviar la pregunta a un tercero, validar que no invente y un aviso adicional. Para ayuda de uso, el texto curado es verificable y alcanza.
- **Voz sintetizada por un proveedor externo:** suena mejor, pero envía el texto de la respuesta fuera de TRAZA, con costo y otro aviso.
- **Ayuda dentro del módulo `conversacion`:** mezcla el registro con la ayuda y choca con el adaptador de Telegram en curso.
- **Que Don Dato ejecute acciones (postular, confirmar, reportar):** contradice la regla de que una persona confirma.

## Consecuencias

### Positivas
- Ninguna pregunta sale de TRAZA salvo la nota de voz, y esa con aviso y por decisión de la persona.
- Cada respuesta se puede auditar contra el texto curado de su pantalla.
- El cambio del doble de ofertas al contrato real es una línea en el arranque del módulo.

### Negativas / Trade-offs
- Las preguntas fuera de lo curado no tienen respuesta; hay que mantener los textos cuando cambia una pantalla.
- La calidad de la voz depende del navegador y del equipo de cada persona; sin voces locales, las respuestas privadas quedan solo escritas.

### Riesgos o acciones de seguimiento
- Cuando `oferta` llegue a `main`, conectar el puerto al contrato real y retirar el doble.
- Cuando se fusione el adaptador de Telegram, evaluar si Don Dato atiende también por ese canal.
- Contar las preguntas sin respuesta por pantalla, sin guardar su texto, para ampliar las ayudas.
