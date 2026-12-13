# Ingesta y conciliación (flujo B)

Una entidad no debería adaptar sus archivos a una plantilla de TRAZA. El sistema propone cómo leerlos, pide revisión donde hay dudas y detecta registros que podrían ser el mismo beneficiario.

Funciones imprescindibles que cubre: 4 (portal de entidades), 5 (importación de CSV y XLSX con mapeo asistido) y 6 (conciliación básica).

## Pasos de la importación

| # | Paso | Qué hace | Quién decide |
|---|---|---|---|
| 1 | Detección | Identifica formato y estructura del archivo | Sistema |
| 2 | Lectura | Obtiene el contenido según el formato | Sistema |
| 3 | Extracción | Interpreta el contenido y obtiene los campos definidos | IA o reglas, como sugerencia |
| 4 | Mapeo | Propone qué columna corresponde a qué campo de TRAZA | IA o reglas, como sugerencia |
| 5 | Normalización | Fechas, teléfonos, nombres, ciudades y tipos de apoyo. El documento de identidad pasa a seudónimo y no se guarda en claro | Sistema |
| 6 | Validación | Campos obligatorios, tipos y valores | Sistema |
| 7 | Conciliación | Busca si el negocio o beneficiario ya existe | Sistema propone |
| 8 | Revisión | La entidad corrige lo dudoso y confirma | Persona |
| 9 | Guardado | Registros, archivo original y su procedencia | Sistema, tras la confirmación |
| 10 | Puntaje | Recalcula el puntaje de cada beneficiario tocado | Sistema |

Ejemplo de mapeo propuesto: "Nombre completo" a nombre del beneficiario, "Nombre del local" a nombre del negocio, "Celular" a teléfono, "Tipo de ayuda" a tipo de apoyo, "Fecha entrega" a fecha de entrega.

La entidad ve el mapeo propuesto (columna original y campo de TRAZA) y puede cambiarlo antes de guardar. Una columna sobre la que el sistema no tiene certeza queda sin mapear para que la entidad la asigne; no se adivina. Las filas con problemas quedan marcadas con su motivo y no se guardan sin revisión.

## Reglas de la conciliación

La conciliación corre en el servidor y sin modelo de lenguaje (ADR [0006](../adr/0006-conciliacion-de-registros.md)). Combina reglas exactas, comparación difusa y señales de apoyo, cuando los datos existan y su uso esté autorizado:

| Comparación | Qué compara |
|---|---|
| Reglas exactas | Seudónimo del documento y teléfono normalizado |
| Comparación difusa (rapidfuzz) | Nombre del negocio, representante y dirección |
| Combinación | Mismo teléfono y mismo nombre de local: una evidencia propia, con el motivo "mismo teléfono y mismo local", que lleva la coincidencia a la banda muy alta. El teléfono solo o el local solo no llegan a ella |
| Señales de apoyo | Distancia en metros entre los puntos de ubicación de los dos negocios, e identificadores que el archivo de una entidad asigna al beneficiario o al negocio, que solo coinciden entre registros de la misma entidad. Pesan menos que el documento y el teléfono, y sin evidencia exacta ni similitud de nombre la coincidencia no pasa de la banda baja |

El resultado es un puntaje de coincidencia que se clasifica en tres bandas. Los umbrales entre bandas son configurables y la entidad los ve junto a cada propuesta.

| Coincidencia | Acción | Efecto en el puntaje |
|---|---|---|
| Muy alta | Proponer vinculación bajo reglas estrictas | Cuenta casi completa, según su puntaje de coincidencia, mientras se confirma |
| Media | Enviar a revisión humana | Cuenta en parte, según su puntaje de coincidencia, hasta que una persona la resuelva |
| Baja | Mantener registros separados | No genera evidencia y no cuenta |

- La IA propone, el sistema valida, la entidad confirma. Toda vinculación la confirma una persona, también las de coincidencia muy alta. Ningún modelo crea entregas confirmadas ni decide por sí solo que dos personas son la misma.
- La recepción previa se mide por tipo de apoyo, programa y periodo: un kit de alimentos no sube el puntaje para herramientas.
- Una coincidencia confirmada cuenta completa en el puntaje; una rechazada deja de contar.
- El motor señala coincidencias; no excluye automáticamente a nadie.
- Una ayuda que aparece en un archivo histórico no es una entrega verificada: se guarda con su fuente, fecha y nivel de certeza.
- No se inventan valores para completar el esquema; los campos ausentes quedan vacíos.
- Los archivos grandes los procesa el proceso trabajador por partes, con límite de costo y posibilidad de retomar. Reintentar o retomar una importación no duplica registros.

Campos mínimos de un registro de ayuda: beneficiario, documento, negocio, teléfono, ciudad, dirección, tipo y descripción del apoyo, monto, fecha y estado de entrega, archivo de origen. Solo la ciudad, el tipo de apoyo y el origen son obligatorios.

## Cruce entre entidades

Decisión del equipo (ADR [0006](../adr/0006-conciliacion-de-registros.md)): cuando la coincidencia es con registros de otra entidad, el resultado es solo "posible duplicado" (el mismo beneficiario con el mismo tipo de apoyo en otra entidad) o "posible complemento" (con otro tipo). El cruce parte siempre de registros del padrón de la propia entidad. Nunca se muestra quién es la persona, qué entidad ni qué recibió en la otra, para que el cruce no funcione como buscador de personas. Los motivos del puntaje siguen la misma regla: la evidencia de otra entidad aparece como una sola línea, sin nombrarla (ver [puntaje](./puntaje-recepcion-previa.md)).

## Privacidad frente a los modelos de IA

- De un archivo importado, el modelo de lenguaje recibe encabezados, valores de catálogo y la forma de cada celda (dígitos como 9, letras como a o A). Nunca recibe documento, nombre ni teléfono. De los encabezados pasan tal cual las palabras del vocabulario de TRAZA (campos, sinónimos, ciudades y tipos de apoyo) y, si no hay otra, una sola palabra desconocida (un nombre de columna como "Rubro", que es lo que el modelo ayuda a mapear). Los números, las dos o más palabras desconocidas, un correo y todo el encabezado de un archivo cuya primera fila parece un registro (más de la mitad de las columnas con palabras desconocidas) llegan como forma, así que un nombre, un correo o una instrucción no salen literales (#43). Límite: una palabra suelta que sea un nombre de persona, en un archivo cuyos demás encabezados son conocidos, pasaría. El proveedor es Anthropic, por su API de Claude, con la inferencia solo en Estados Unidos (ADR [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md)).
- La comparación de datos personales para la conciliación se hace en el servidor, sin modelo de lenguaje.
- Si el modelo duda sobre una columna, se abstiene y la deja sin mapear.
- Sin la llave del proveedor, la capacidad de IA se apaga: el mapeo lo propone un conjunto de reglas por nombre de columna y la entidad lo completa a mano (ADR [0003](../adr/0003-configuracion-y-secretos.md)).
- Una prueba automática importa archivos con datos reconocibles y comprueba que ninguna llamada al modelo los contiene.

## Módulos que toca

Ingesta, Conciliación, Puntaje (recálculo), Identidad y acceso, Auditoría. El procesamiento de archivos grandes corre en el proceso trabajador (ver [arquitectura/vista-general.md](../arquitectura/vista-general.md)). Las librerías de lectura, extracción y comparación están fijadas en el ADR [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md); el modelo de lenguaje, en el ADR [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md); la conciliación, en el ADR [0006](../adr/0006-conciliacion-de-registros.md); el puntaje que consume sus resultados, en el ADR [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md).

## Decisión del equipo (ADR 0002, 0006 y 0011)

La propuesta pide comparación difusa con umbrales explicables y revisión humana, y deja abiertas las decisiones técnicas. Lo siguiente lo añadió el equipo y no está en la propuesta:

- El cruce entre entidades que responde solo "posible duplicado" o "posible complemento" (ADR [0006](../adr/0006-conciliacion-de-registros.md)).
- La forma de cada celda como único contenido de las celdas que ve el modelo de lenguaje (ADR [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md)).
- El seudónimo del documento con llave versionada y la comparación del teléfono por un índice con otra llave (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) y [0006](../adr/0006-conciliacion-de-registros.md)).
- La conciliación de datos personales en el servidor, sin modelo de lenguaje (ADR [0006](../adr/0006-conciliacion-de-registros.md)).
- Que reintentar o retomar una importación no duplique registros (exigencia de [reglas](../producto/reglas.md)).

## Criterios de aceptación (resumen)

Un CSV y un XLSX con nombres de columna distintos se importan sin editarlos antes; la entidad ve y puede cambiar el mapeo antes de guardar; los registros con problemas quedan marcados con el motivo y no se guardan sin revisión; un beneficiario registrado por chat aparece como posible coincidencia al importar un archivo que lo incluye; ninguna vinculación se crea sin la confirmación de una persona; cada registro importado conserva el archivo original y quién lo cargó; ninguna llamada al modelo contiene documento, nombre ni teléfono; los motivos del puntaje de una entidad no revelan la entidad ni el apoyo de otra.
