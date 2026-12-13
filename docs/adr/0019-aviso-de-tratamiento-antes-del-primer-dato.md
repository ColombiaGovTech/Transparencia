# ADR-0019: Aviso de tratamiento aceptado antes del primer dato del comerciante

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #110

## Contexto

El flujo de producto (paso A1.1) abre el registro con el aviso de datos. El aviso dice qué se guarda, para qué y quién lo ve, y menciona que otra entidad que atienda a la misma persona puede ver qué le entregaron, para coordinar. Si la persona no lo acepta, no sigue.

Hoy la aceptación llega al final. En el formulario web, el aviso se muestra antes de la primera pregunta y la casilla de aceptación está en el resumen: sin ella no se guarda nada (`src/app/modulos/registro/html.py`, [flujo A](../flujos/a-registro.md)). En el chat, el recorrido es aviso previo de proveedores de voz y lenguaje (solo si la capacidad de IA está activa), recogida de datos, resumen, aviso de tratamiento y confirmación (`src/app/modulos/conversacion/motor.py`). Entre el resumen y la confirmación, el servidor guarda lo declarado en un borrador de 30 minutos en memoria. El borrador existe, por tanto, antes de que la persona acepte.

El texto vigente (`src/app/modulos/registro/catalogos.py`, versión "v1-mvp-ficticio") dice que los datos sirven para coordinar y verificar entregas y que el negocio puede aparecer como candidato en las jornadas de las entidades que atienden su zona. No dice que otra entidad pueda ver qué le entregaron, y no menciona los derechos del titular ni identifica al responsable.

Hay dos avisos distintos. El de proveedores (voz a Microsoft y texto a Anthropic, ambos en Estados Unidos) lo definen los [ADR 0005](./0005-transcripcion-de-audio.md) y [0011](./0011-modelo-de-lenguaje-para-la-extraccion.md), y rechazarlo deja al comerciante en el camino de formulario sin IA. El de tratamiento es el que acepta el registro.

Ley 1581 de 2012, según su texto ([consultado el 2026-12-13](https://www.alcaldiabogota.gov.co/sisjur/normas/Norma1.jsp?i=49981)):

- Artículo 9: el tratamiento requiere autorización previa e informada, obtenida por un medio que permita consultarla después.
- Artículo 4, literal c: los datos personales no pueden obtenerse ni divulgarse sin autorización previa, salvo mandato legal o judicial.
- Artículo 12: al pedir la autorización se informa el tratamiento y su finalidad, el carácter facultativo de las respuestas sobre datos sensibles o de menores, los derechos del titular y la identificación del responsable; el responsable conserva prueba de ello.
- Artículo 13: la información se puede suministrar a los titulares, a entidades públicas en ejercicio de sus funciones y a terceros autorizados por el titular o por la ley.

Si recibir y retener el borrador antes de la aceptación cuenta como obtener el dato sin autorización previa, es una pregunta para el abogado que revisa los avisos antes de un piloto con datos reales ([seguridad y privacidad](../arquitectura/seguridad-y-privacidad.md)). Este ADR no la resuelve: mover la aceptación al inicio la elimina.

## Decisión

Se propone adoptar el flujo (opción B):

1. Antes de pedir el primer dato, el formulario web, el chat web y WhatsApp muestran el aviso de tratamiento y piden aceptarlo. Sin aceptación, el servidor no recibe campos ni crea borrador.
2. El aviso lleva una versión nueva con lo que pide el flujo: qué se guarda, para qué, quién lo ve y que otra entidad que atienda a la misma persona puede ver qué le entregaron, para coordinar. Agrega los derechos del titular y la identificación del responsable (artículo 12). El alcance exacto de lo que otra entidad ve lo fija el [ADR 0021](./0021-nombre-de-la-otra-entidad-en-lo-que-traza-aporta.md), y el texto no promete más de lo que el producto hace.
3. En el chat, el aviso de tratamiento y el de proveedores van en una sola pantalla con dos respuestas: tratamiento, obligatoria, y proveedores, opcional. Rechazar el segundo sigue llevando al formulario campo por campo, sin IA.
4. Queda guardada la prueba de la aceptación: versión del aviso, momento y canal. Hoy se guarda la versión en el registro y en la auditoría (`registro/motor.py`); se agregan el momento y el canal. La persona puede pedir copia (artículos 8, literal b, y 12, parágrafo).
5. Quien no acepta recibe un mensaje que dice que sin aceptación no se registra y que no se guardó nada.

Razones:

- El artículo 9 pide la autorización antes del tratamiento, y hoy llega después de que el servidor tiene el borrador.
- El flujo de coordinación entre entidades solo se apoya en la autorización de la persona si el aviso lo dice cuando la pide (artículos 12 y 13). Esa mención no existe en el texto de hoy.
- El costo es una pantalla antes de la primera pregunta.

## Alternativas consideradas

| Opción | A favor | En contra |
|---|---|---|
| A. Mantener la aceptación al final, en el resumen | Una pantalla menos antes de empezar y nada que cambiar | El borrador existe antes de la aceptación, y el texto de hoy no cubre la coordinación entre entidades |
| B. Adoptar el flujo: aceptar antes de seguir, con la mención de la coordinación (propuesta, con el aviso de proveedores en la misma pantalla del chat) | La autorización es previa y el texto cubre lo que otra entidad ve | Una pantalla más antes de la primera pregunta |
| Aceptar al inicio y volver a pedir la aceptación en el resumen | Doble constancia | Se descarta: la segunda aceptación no agrega autorización y alarga el registro |

## Consecuencias

### En el código

- `registro/html.py` y `registro/rutas.py`: el formulario sin JavaScript pasa a dos pasos, una página con el aviso y un botón de aceptación, y después el formulario. La aceptación se guarda en el estado del servidor atado a la cookie `__Host-traza-formulario` que el formulario ya usa (CSRF y borrador). La casilla del resumen desaparece.
- `conversacion/motor.py`: las fases pasan a aviso (tratamiento y proveedores), recogida, resumen y confirmación; la fase de tratamiento al final se elimina. Hasta aceptar, ningún mensaje se interpreta.
- `registro/catalogos.py`: `AVISO_TRATAMIENTO_VERSION` y su texto suben de versión.
- Se actualizan [flujo A](../flujos/a-registro.md) (las líneas que dicen que la aceptación se pide al final) y `docs/arquitectura/seguridad-y-privacidad.md`. Si se acepta este ADR, se revisa si el estado de los ADR 0005 y 0011 pasa a "Aceptado, reemplazado en parte por ADR-0019", porque su aviso único cambia de contenido.

### En las pruebas

- `test_registro.py` y `test_registro_canal.py`: el caso "sin aceptar el aviso permanece en el resumen y no guarda nada" se reemplaza por "sin aceptar no se recibe ningún campo y el almacén de borradores no crece".
- `test_conversacion.py` y `test_conversacion_chat.py`: ningún mensaje se interpreta ni llega a un proveedor antes de la aceptación; rechazar solo el aviso de proveedores deja seguir sin IA.
- Una prueba de contenido comprueba que la versión vigente del aviso contiene la frase de coordinación, los derechos y el responsable.
- Una prueba comprueba que la aceptación guarda versión, momento y canal.
- `frontend/scripts/probar-registro.mjs` recorre el camino con y sin aceptación.

### En los datos y la privacidad

- Un registro nuevo lleva la versión del aviso aceptado, el momento y el canal. Es una migración que agrega columnas, sin borrar nada (regla 2).
- Quien no acepta no deja ningún dato en el servidor.
- El abogado revisa el texto antes de un piloto con datos reales. Este ADR no es un concepto jurídico.

### Negativas y riesgos

- Una pantalla más antes de la primera pregunta, en celulares de gama baja con conexión lenta. El aviso debe caber en una pantalla y la página mantenerse liviana (criterio de acceso de TRAZA). No hay medición de cuántas personas abandonan ahí.
- El texto de la mención de coordinación debe coincidir con lo que el producto hace. Si se publica antes de que exista lo que describe (ADR 0021), promete de más; si queda corto, no cubre lo que se muestra a otra entidad.
- Los registros hechos con la versión anterior del aviso no cubren la coordinación. Qué se hace con ellos lo decide el abogado.

## Issue que se abriría si se acepta

"feat(registro): aviso de tratamiento aceptado antes del primer dato, con la coordinación entre entidades (A1.1)", con la columna de prueba de aceptación y el cambio de fases del chat.
