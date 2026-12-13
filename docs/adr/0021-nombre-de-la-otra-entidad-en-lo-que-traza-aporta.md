# ADR-0021: Nombre de la otra entidad en lo que TRAZA aporta a quien carga un listado

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #110

## Contexto

Al terminar de cargar un listado, el flujo de producto (paso B4.7, "Lo que TRAZA te aporta") muestra a la entidad, solo de las personas que acaba de cargar y con coincidencia confirmada, qué recibieron de otras fuentes y de cuáles no hay evidencia. El nombre de la otra entidad aparece únicamente si se cumplen tres condiciones: el beneficiario es compartido, su solicitud está verificada y la finalidad es coordinar entregas. Cada consulta queda en el registro de accesos de esa persona, y la persona puede ver qué entidad consultó sus datos, cuándo y con qué finalidad (paso A2.5).

Hoy se hace lo contrario. La tabla de exigencias de [reglas.md](../producto/reglas.md) dice que el cruce entre entidades responde solo "posible duplicado" o "posible complemento", solo sobre registros del padrón de la propia entidad, y que en los motivos del puntaje la evidencia de otra entidad es una sola línea, sin nombrar la entidad ni lo que entregó (regla 5). Lo decidieron el [ADR 0006](./0006-conciliacion-de-registros.md), decisión 8 ("sin entidad, apoyo ni puntaje"), y el [ADR 0007](./0007-calculo-del-puntaje-de-recepcion-previa.md), decisión 7. El código lo aplica con la línea "evidencia de otra entidad" (`src/app/modulos/puntaje/motor.py`) y `test_puntaje_privacidad.py` lo prueba.

El paso B4.7 va más lejos que nombrar. Pide también "qué recibieron", que hoy se retiene. Son tres niveles:

| Nivel | Qué ve la entidad | Estado |
|---|---|---|
| 1 | Clase ("posible duplicado" o "posible complemento") y una línea "evidencia de otra entidad" | Vigente |
| 2 | Tipo de apoyo y periodo recibidos de otras fuentes | Lo pide B4.7 |
| 3 | Nombre de la entidad que lo entregó | Lo pide B4.7, con tres condiciones |

Lo que el repositorio no tiene:

- El registro de accesos que la persona pueda ver (A2.5). La bitácora solo la ve el administrador de la organización que actúa (política `auditoria_ver`, migración `0003_tablas_nucleo.sql`).
- Una definición de "solicitud verificada". El glosario usa "verificado" solo para la entrega confirmada con QR. El flujo la pone como condición distinta de que el beneficiario sea compartido.

Ley 1581 de 2012, según su texto ([consultado el 2026-12-13](https://www.alcaldiabogota.gov.co/sisjur/normas/Norma1.jsp?i=49981)): el artículo 13 permite suministrar la información a los titulares, a entidades públicas en ejercicio de sus funciones y a terceros autorizados por el titular o por la ley; el artículo 4, literal f, limita el tratamiento a las personas autorizadas por el titular o previstas en la ley; el artículo 8, literal c, da al titular el derecho a ser informado del uso de sus datos; el artículo 12 exige informar la finalidad al pedir la autorización. Las entidades de TRAZA incluyen fundaciones y empresas ([glosario](../producto/glosario.md)), que no son entidades públicas: para ellas, lo que ven de otra depende de la autorización de la persona. No es un concepto jurídico.

## Decisión

Se propone adoptar el flujo (opción B), con tres requisitos previos que se construyen primero:

1. El aviso de tratamiento del [ADR 0019](./0019-aviso-de-tratamiento-antes-del-primer-dato.md) dice de forma expresa lo que otra entidad ve: qué se le entregó y qué entidad se lo entregó. El texto del flujo (A1.1) cubre "qué le entregaron" y no el nombre; hay que ampliarlo.
2. Existe el registro de accesos visible para la persona (A2.5), con entidad, momento y finalidad.
3. Se define "solicitud verificada". Hipótesis de trabajo: el registro vigente (no anulado) de una persona que aceptó la versión del aviso que cubre la coordinación. El líder la confirma antes del issue.

Con eso, B4.7 funciona así:

- Solo para personas que esa entidad cargó en la importación que acaba de guardar, con coincidencia confirmada por una persona (regla 1). Ninguna búsqueda libre.
- Nivel 2 para toda persona que cumple lo anterior; nivel 3 solo si además la solicitud está verificada y quien consulta declara la finalidad "coordinar entregas", de una lista cerrada.
- Cada consulta escribe una fila en el registro de accesos de la persona, con la finalidad y sin datos personales en el detalle.
- Las funciones de la base devuelven solo las columnas permitidas. El nivel 2 no devuelve el identificador de la otra organización, ni el archivo, ni el factor del puntaje.

Razones:

- La coordinación entre entidades es el motivo de TRAZA: sin saber con quién coordinar, la entidad que ve "posible duplicado" solo puede preguntarle a la persona.
- Las condiciones del flujo acotan el riesgo: la persona ya está en la lista de la entidad, la coincidencia la confirmó un humano y la persona puede ver quién consultó.
- Los tres requisitos previos ponen la base legal y la trazabilidad antes del código que expone el dato.

## Alternativas consideradas

| Opción | A favor | En contra |
|---|---|---|
| A. Mantener los ADR 0006 y 0007 | Ya está hecho y probado, y no depende de nada nuevo | La entidad ve que hay un duplicado y no sabe con quién coordinar. No cumple B4.7 |
| B. Adoptar el flujo, con los tres requisitos previos (propuesta) | Cumple el propósito de coordinar, con condiciones, registro y autorización de la persona | Depende de tres piezas nuevas y amplía lo que sale de una organización |
| Nombre solo por solicitud de coordinación que la otra entidad acepte | La otra entidad decide si se identifica | Se descarta: agrega una pantalla y una espera, y protege menos de lo que parece, porque el tipo de apoyo y el periodo del nivel 2, cruzados con la oferta pública de cada entidad (pasos C5 e I7 del flujo), bastan para deducir quién entregó cuando pocas ofrecen ese apoyo |

## Consecuencias

### En el código

- `puntaje` e `ingesta`: una función de contrato que, dada la importación recién guardada, devuelve por persona el nivel 2 y, si corresponde, el 3. Va con una función SQL con permisos propios (`SECURITY DEFINER`, como `acceso_tomar_membresia`) que lee las evidencias de otras organizaciones y devuelve solo las columnas permitidas (regla 3).
- Una tabla de accesos, solo de inserción y con anulación en vez de borrado, más una política y una función para que la persona lea las filas que la nombran. La pantalla de la persona va en `frontend/src/comerciante/mi-registro.jsx` y la de la entidad en `frontend/src/entidad/importaciones.jsx`.
- Se actualizan `reglas.md` (la fila del cruce y de los motivos del puntaje), el glosario ("Evidencia de otra entidad"), [puntaje-recepcion-previa.md](../flujos/puntaje-recepcion-previa.md) y [b-ingesta-y-conciliacion.md](../flujos/b-ingesta-y-conciliacion.md). El estado de los ADR 0006 y 0007 pasa a "Aceptado, reemplazado en parte por ADR-0021", en la decisión 8 y la 7.

### En las pruebas

- `test_puntaje_privacidad.py` se reescribe por niveles. Sin coincidencia confirmada, nada; tampoco con una coincidencia sin resolver o rechazada. Para una persona que la entidad no cargó, nada. El nivel 2 no trae nombre, identificador, archivo ni factor. El nivel 3 exige solicitud verificada y finalidad.
- Cada consulta crea una fila de acceso que la persona lee y que ninguna otra persona lee.
- La prueba del ADR 0007 que intenta obtener datos de otra entidad desde los motivos sigue, con el alcance nuevo: lo que se ve es exactamente lo de cada nivel y nada más.
- Pruebas de RLS que intentan leer evidencias de otras organizaciones fuera de la función.

### En los datos y la privacidad

- El registro de accesos es un dato nuevo sobre la persona: qué entidad consultó sus datos, cuándo y para qué. Se guarda sin borrado y sin datos personales en el detalle.
- El dato que antes no salía de una organización (qué recibió una persona de otra) sale hacia la entidad que la tiene en su lista. Por eso la autorización de la persona y la finalidad son condiciones.
- El comerciante ve el registro de accesos en su cuenta, como pide el flujo (A2.5, y el artículo 8, literal c, de la ley).

### Negativas y riesgos

- La entidad que ve el nivel 2 puede deducir a la otra entidad cuando pocas ofrecen ese apoyo. La condición del nivel 3 no impide esa deducción; la transparencia hacia la persona sí la deja registrada.
- El ADR 0007 ya acepta que el puntaje total deja ver el peso de las evidencias ajenas. Esto amplía esa fuga de manera deliberada.
- Las personas registradas con una versión anterior del aviso no autorizaron este uso. Qué se hace con ellas lo decide el abogado.
- Los tres requisitos previos pueden demorar B4.7. Mientras tanto vale el nivel 1.

## Issue que se abriría si se acepta

Tres, en este orden: el de aviso (ADR 0019); "feat(identidad): registro de accesos visible para la persona (A2.5)"; y "feat(ingesta): lo que TRAZA le aporta a la entidad al cargar un listado (B4.7)", que depende de los dos anteriores y de la definición de "solicitud verificada".
