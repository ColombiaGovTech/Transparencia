# Seguridad y privacidad

TRAZA maneja datos de personas afectadas por un desastre: contacto, ubicación del negocio y condición de víctima. Una filtración les hace daño directo. Este documento fija los controles que cumple la arquitectura; cada uno se comprueba con una prueba automática. Las reglas 4 (nada público es personal), 5 (acceso por autorización) y 6 (todo deja rastro) se hacen cumplir en la base de datos y no dependen de que cada pantalla filtre bien.

## Controles en la base de datos

| # | Control | Regla | Origen |
|---|---|---|---|
| 1 | El documento de identidad no se guarda en claro. Se guarda un seudónimo HMAC-SHA256 calculado con el tipo y el número del documento, con una llave secreta, versionada y separada de las demás; la versión de la llave queda en cada fila. Un hash sin llave no sirve: los números de documento posibles son pocos y se revierten por enumeración en segundos. El seudónimo sigue siendo dato personal para quien tiene la llave, por eso nunca se publica. Como el documento no se guarda, la llave no se rota recalculando desde cero: se encadena el seudónimo anterior con la llave nueva o se recalcula cuando la persona vuelve a presentar su documento | 5 | ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) |
| 2 | Los datos de contacto se guardan cifrados por campo, con cifrado autenticado y datos asociados que atan cada texto cifrado a su fila y a su campo: no se puede copiar el teléfono de una persona a otra. La llave maestra es un secret versionado. Para buscar por teléfono se guarda un índice ciego, un HMAC del teléfono normalizado con una llave distinta de la del documento, porque un hash simple de un celular se revierte igual que el de una cédula | 5 | ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) y [0003](../adr/0003-configuracion-y-secretos.md) |
| 3 | Permisos por fila: RLS forzado en todas las tablas. La aplicación se conecta con un rol sin superusuario y sin BYPASSRLS, que asume el rol de aplicación en cada transacción y fija sus claims con un valor local a la transacción. PostgreSQL documenta que los superusuarios y los roles con BYPASSRLS siempre saltan las políticas y que el dueño de la tabla también, salvo que la tabla use FORCE ROW LEVEL SECURITY. Las políticas leen los claims que fija la aplicación: la base impide que una ruta lea lo que no le toca, pero no verifica la identidad declarada. Por eso los claims se fijan en un solo componente auditado, todo SQL va parametrizado y una prueba comprueba que ninguna ruta puede cambiarlos a mitad de la transacción | 5 | ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) |
| 4 | Las funciones que se ejecutan con los privilegios de su dueño (SECURITY DEFINER) pertenecen a un rol sin login ni superusuario, fijan su `search_path` con `pg_temp` al final, tienen retirado el permiso de ejecución a PUBLIC y devuelven solo las columnas necesarias. Verifican el rol, la organización y el permiso al inicio | 5 | Esta arquitectura |
| 5 | Ninguna ruta que atiende peticiones usa un rol que salte las políticas. Las rutas públicas usan un rol que solo puede leer el corte publicado. Las migraciones usan otro rol y otra credencial, que no está en el servidor en reposo | 4 y 5 | ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) y [0003](../adr/0003-configuracion-y-secretos.md) |
| 6 | Nada se borra. Los registros se anulan con fecha, autor y motivo. Un trigger bloquea DELETE y TRUNCATE (PostgreSQL admite triggers de TRUNCATE solo por sentencia) y el rol de la aplicación no tiene permiso DELETE. El dueño de la tabla podría desactivar un trigger con ALTER TABLE, por eso el rol administrador se usa solo en el CD. Una migración no elimina datos: una prueba de CI rechaza DELETE, TRUNCATE y DROP sobre tablas o columnas con datos | 6 | ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) y esta arquitectura |
| 7 | La bitácora solo admite inserciones, está encadenada (cada fila incluye el hash de la anterior, calculado en la base dentro de la transacción) y registra cada consulta a datos personales | 6 | Esta arquitectura |
| 8 | Lo público se calcula en la base, con un mínimo de 5 personas por zona (k mayor o igual a 5) y supresión secundaria. Una prueba automática intenta reidentificar por diferencia antes de publicar cada corte; si falla, queda el último corte válido | 4 | ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md) |
| 9 | El cruce entre entidades devuelve solo la clase ("posible duplicado" o "posible complemento"), nunca quién ni qué recibió en otra entidad. Los motivos del puntaje siguen la misma regla: de otra entidad solo muestran la línea "evidencia de otra entidad", sin entidad, archivo, fecha ni factor. Corre solo sobre filas que la entidad ya importó, con cuota diaria por organización y registro de cada cruce. Una alerta señala los lotes con una proporción anormal de filas sin coincidencia, que es la señal de alguien que enumera documentos | 5 | ADR [0006](../adr/0006-conciliacion-de-registros.md) |
| 10 | Los registros de la aplicación y de PostgreSQL no contienen datos personales. La aplicación registra solo una lista de campos permitidos (hora, ruta, método, estado, latencia, rol, organización, identificador de usuario e identificador de petición), nunca cuerpos, cookies ni parámetros SQL. En PostgreSQL, `log_statement` queda en `none` y `log_parameter_max_length` y `log_parameter_max_length_on_error` en 0. Los errores al cliente son genéricos y llevan un identificador de petición | 4 y 5 | Esta arquitectura |

Para calcular el corte público sin exponer filas, `traza.organizaciones_para_simulacion()` es la única función que enumera organizaciones. Devuelve solo identificadores, es `SECURITY DEFINER` y pertenece a `traza_funciones`; el rol público no la ejecuta. Cada lectura posterior abre una sesión con los claims de esa organización, así que RLS sigue aplicando y la función nunca devuelve datos de personas.

## Datos hacia proveedores externos

| Destino | Qué recibe | Qué no recibe | Controles | ADR |
|---|---|---|---|---|
| Modelo de lenguaje (Claude de Anthropic, inferencia en Estados Unidos), en archivos de entidades | Encabezados, valores de catálogo y la forma de cada celda (dígitos como 9, letras como a o A) | Documento, nombre, teléfono y contenido personal de las celdas | La IA propone y una persona confirma; si duda, se abstiene; la salida se valida contra un esquema; el modelo no tiene herramientas de escritura ni de red; apagado si falta la llave | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0003](../adr/0003-configuracion-y-secretos.md), [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) |
| Modelo de lenguaje (Claude de Anthropic, inferencia en Estados Unidos), en el registro del comerciante | El texto que el comerciante escribe o su transcripción, después del aviso previo | El documento: se pide en un campo propio del formulario o del chat web y lo valida el servidor con reglas; WhatsApp no lo pide | El comerciante confirma el resumen antes de guardar; `inference_geo` en `us`; retención cero antes de un piloto con datos reales; apagado si falta la llave | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0003](../adr/0003-configuracion-y-secretos.md), [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) |
| Voz a texto (Azure AI Speech, región East US 2) | La nota de voz, desde la memoria de la API | El audio no se escribe en disco, ni en la base ni en los registros | Aviso previo que nombra proveedores y países de la voz y del texto; escribir siempre es una alternativa; la transcripción se guarda como mensaje de la conversación y la auditoría registra proveedor y duración, sin contenido | [0005](../adr/0005-transcripcion-de-audio.md), [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) |
| Telegram Bot API (canal vigente) | Mensajes del chat, notas de voz (descargadas solo en memoria) y avisos | Datos personales ni montos en avisos | Secreto `X-Telegram-Bot-Api-Secret-Token` en webhook, idempotencia por `update_id`, consentimiento previo y apagado si falta el token o no es el canal activo | [0004](../adr/0004-canal-conversacional.md), [0014](../adr/0014-telegram-como-canal-mensajeria.md) |
| WhatsApp Cloud API (apagado por configuración, reactivable en `conversacion.canal_mensajeria`) | Mensajes del chat y notificaciones por plantilla | Datos personales en las plantillas; nunca el documento de identidad | Firma `X-Hub-Signature-256`, idempotencia por `message_id`, consentimiento previo y apagado mientras el canal activo sea Telegram o falten secrets | [0004](../adr/0004-canal-conversacional.md), [0014](../adr/0014-telegram-como-canal-mensajeria.md) |

La prueba de esta frontera envía a la capa de extracción un archivo con datos reconocibles (documentos, teléfonos y nombres de prueba) y comprueba que la solicitud al modelo solo contiene encabezados, catálogos y formas.

## Controles por actor y por flujo

| Control | Regla | Dónde se comprueba |
|---|---|---|
| El QR lleva un identificador aleatorio, generado con un generador criptográfico, sin datos personales y revocable; cada beneficiario tiene uno vigente | 2 | Flujos A y C |
| El escaneo valida que el QR pertenece a esa entrega y la deja confirmada una sola vez; un QR ajeno o revocado se rechaza, y la validación tiene límite de frecuencia | 2 y 3 | Flujo C |
| Sin QR, la entrega queda "reportada", en revisión; la confirmación alternativa nunca lleva a "confirmada", y solo el QR opaco de la persona la confirma después | 3 | Flujo C |
| El entregador solo ve las entregas que tiene asignadas, y la política de la base lo impone | 5 | Flujo C |
| El puntaje solo lo ven las entidades autorizadas; nunca el público ni los entregadores. Cada entidad ve el detalle de sus propias evidencias y, de otras entidades, una línea agregada | 5 y 8 | Puntaje |
| La ubicación del entregador solo existe durante la jornada, con su permiso, y se guarda solo lo necesario para auditar | 5 | Flujo C |
| El beneficiario nunca comparte ubicación en vivo | 5 | Flujo C |
| Un mensaje de WhatsApp prueba que alguien tiene ese número en ese momento, no que sea el beneficiario. Las notificaciones no llevan documento, monto ni nombre del programa | 5 | Canal conversacional |

## Amenazas y controles por componente

| Componente | Amenaza | Control |
|---|---|---|
| Webhooks de mensajería (Telegram / WhatsApp) | Mensajes falsos, repetición de un evento, inundación | Verificación en tiempo constante (`X-Telegram-Bot-Api-Secret-Token` en Telegram o `X-Hub-Signature-256` en WhatsApp); clave de idempotencia (`update_id` / `message_id`) para no reprocesar duplicados; solo responde el canal elegido en `conversacion.canal_mensajeria`; long polling deshabilitado fuera de `local` |
| Formulario y chat web | Robo o fijación de sesión, CSRF, XSS, datos en la caché de un teléfono compartido | Cookie de sesión con prefijo `__Host-` (exige Secure, sin Domain y Path=/), HttpOnly y SameSite=Lax, con vencimiento; token CSRF en el formulario sin JavaScript; CSP estricta; `Cache-Control: no-store` en vistas con datos; nada identificable guardado en el teléfono |
| API | Acceso a datos ajenos por identificador adivinado, mensajes de error con detalle, cuerpos enormes, fuerza bruta | Identificadores aleatorios y política por fila en cada lectura; errores genéricos; límite de tamaño de cuerpo y de frecuencia en Nginx y en la API; proyección explícita de campos; la autorización vive en la base y en cada ruta, no en un único filtro previo |
| Archivos de entidades | Fórmulas que se ejecutan al reabrir una exportación, XML que consume memoria, archivos gigantes, el cruce usado como oráculo de documentos | openpyxl no se protege por defecto contra ataques de expansión de XML (documentación oficial), así que se instala defusedxml; límites de tamaño y de filas configurables; las celdas se leen como valores y no se evalúan fórmulas; formato validado por campo al importar; al exportar, toda celda que empiece por `=`, `+`, `-`, `@`, tabulador o retorno de carro se antepone con una comilla simple; el cruce sigue las reglas del control 9 |
| Tablero público | Reidentificación por diferencias entre cifras, entre vistas o por texto libre en las etiquetas | Control 8 y la prueba de reidentificación descrita abajo; las etiquetas de grupo salen de catálogo |
| Modelo de lenguaje | Inyección de instrucciones en un archivo o en un texto del comerciante, datos personales enviados al proveedor | El modelo recibe solo lo descrito en la tabla de datos hacia proveedores; salida con esquema validado; sin herramientas con efectos; el texto de entrada es dato y nunca instrucción |
| Caché de Cloudflare | La regla de caché del corte público alcanza rutas privadas y una respuesta con datos personales se sirve a otra persona | La regla se limita al prefijo de las rutas públicas; las rutas privadas responden `Cache-Control: no-store`; una prueba en staging comprueba que ninguna ruta privada devuelve `CF-Cache-Status: HIT` y que la ruta pública no trae `Set-Cookie` |
| Base de datos | Aplicación conectada con privilegios de más, alguien desactiva RLS o triggers | Controles 3 a 7; PostgreSQL sin puerto público; copia de seguridad cifrada fuera de la VPS |
| CI y despliegue | Llaves en el repositorio, dependencias vulnerables, servidor suplantado en el despliegue | gitleaks en el CI; secrets separados por entorno y por propósito; dependencias con versiones fijadas y revisión de vulnerabilidades conocidas en el CI; huella del servidor fijada en el despliegue |

## Prueba de reidentificación por diferencia

Corre antes de cada publicación y en el CI, con datos sintéticos de casos borde (zonas con 4, 5 y 6 personas y un total con una sola celda suprimida). Si falla, no se publica: queda el último corte válido y el fallo se registra en la auditoría, sin datos personales (ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md)).

1. Ninguna cifra publicada queda entre 1 y k menos 1 personas, con k de 5 como mínimo. Una celda con 1 a 4 se publica como "menos de 5"; el cero se publica.
2. Para cada par de cifras relacionadas del mismo corte (un total y su parte, o las entregas de una zona y sus confirmadas), la diferencia no queda entre 1 y k menos 1. Si no se cumple, se suprime la parte.
3. Si dentro de un total queda suprimida una sola celda, se suprime también la siguiente más pequeña, para que no se deduzca restando.
4. La respuesta pública no contiene identificadores internos, documentos, teléfonos ni nombres. Las etiquetas (zona, ciudad, tipo de apoyo, estado) salen de catálogos, nunca de texto libre.
5. Las capas derivadas, como la de necesidad reportada y poca atención, se calculan solo con cifras ya publicadas.

k se mide en personas distintas aunque la cifra cuente negocios o entregas. Cada corte se compara además con el anterior y las celdas que cambian entre 1 y k menos 1 se registran como advertencia, sin bloquear la publicación; bloquearla impediría mostrar una entrega nueva. Límite conocido: la diferencia entre dos cortes consecutivos de una zona puede mostrar que ocurrió una entrega en ella, sin decir a quién. El control de ese riesgo es el intervalo entre cortes (ADR [0010](../adr/0010-actualizacion-en-vivo.md)).

## Clasificación de la información

| Nivel | Qué incluye | Dónde puede estar |
|---|---|---|
| Pública | Cifras agregadas por zona que superan el umbral y la geometría de las zonas | Observatorio en Cloudflare Pages y rutas públicas de la API |
| Interna | Datos operativos sin identificar personas | Plataforma privada |
| Confidencial | Lo que identifica o permite seguir a una persona: nombre, datos de contacto, seudónimo del documento, ubicación del negocio, necesidades declaradas, puntaje, posición del entregador | Plataforma privada, con permiso y registro de acceso |
| Secreto | Llaves, contraseñas y tokens | Solo como secrets del Environment y en el servidor con permisos 600; nunca en el repositorio, en la base en claro ni en los registros |

## Pruebas mínimas antes de cualquier dato real

- Una entidad intenta leer registros de otra y la base lo rechaza.
- Un entregador intenta leer o confirmar una entrega ajena y la base lo rechaza.
- La aplicación se conecta con un rol sin privilegios, no puede saltarse las políticas y no puede ejecutar DELETE ni TRUNCATE; con el rol administrador, el trigger los rechaza.
- Las pruebas de políticas recorren cada combinación de rol y tabla.
- Ninguna respuesta pública contiene nombres, teléfonos, documentos, puntajes ni coordenadas exactas.
- Una zona por debajo del umbral no publica su cifra ni se puede deducir por diferencia.
- Las llamadas al modelo de lenguaje no llevan datos personales de archivos (prueba con archivos de datos reconocibles) y la respuesta del proveedor informa `inference_geo` en `us`.
- Ninguna ruta puede cambiar los claims de la sesión a mitad de la transacción, y los motivos del puntaje de una entidad no revelan nada de otra salvo la línea "evidencia de otra entidad".
- Un webhook con firma inválida se rechaza y uno repetido no duplica el registro.
- Un QR revocado o ajeno no confirma ninguna entrega.
- Un archivo XLSX con XML hostil no agota la memoria del proceso trabajador.
- Los registros de una sesión de prueba no contienen documentos ni teléfonos.
- La restauración de un respaldo en un entorno aislado pasa las pruebas de políticas.
- El teléfono y el documento no aparecen en claro en las columnas del beneficiario; el índice ciego del teléfono usa una llave distinta de la del documento y la configuración rechaza una llave repetida entre bloques (`test_datos_personales.py`, controles 1 y 2).
- El contacto cifrado copiado a otra persona no se descifra, y solo lo descifra quien la matriz permite: el entregador no, y un beneficiario anulado tampoco entrega su contacto. Todo descifrado pasa por `nucleo.contacto`, incluido el teléfono del enlace de acceso: cada lectura deja su entrada en la bitácora, sin el dato, y si la entrada no se puede escribir no se entrega nada (`test_datos_personales.py`, controles 2 y 7).
- Sin una versión publicada del aviso de tratamiento no se guarda el beneficiario, y la aceptación queda con su fecha y su versión, también cuando la persona se registra por su cuenta. Quien anula una aceptación firma con su propio nombre, y una anulada conserva su fecha, su autor y su motivo (`test_datos_personales.py`).
- Una persona es un solo beneficiario vigente por organización, también ante dos registros simultáneos: lo garantiza un índice único en la base (`test_datos_personales.py`).
- Tras rotar la llave del documento, el seudónimo se compara con la versión que guarda y se recalcula con la vigente cuando la persona lo presenta de nuevo, sea quien opera la organización o el propio comerciante; nunca baja de versión (`test_datos_personales.py`, control 1).
- gitleaks en cero sobre el repositorio.

## Marco normativo

El tratamiento de datos personales en Colombia se rige por la Ley 1581 de 2012 y sus decretos reglamentarios; la publicación de información pública, por la Ley 1712 de 2014. La transferencia de datos personales a otros países está regulada por el artículo 26 de la Ley 1581 y por la Circular Externa 005 de 2017 de la Superintendencia de Industria y Comercio, que lista los países con nivel adecuado de protección. La voz del comerciante se procesa en Estados Unidos, en Azure AI Speech (ADR [0005](../adr/0005-transcripcion-de-audio.md)), y su texto va a Anthropic, con inferencia en Estados Unidos (ADR [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md)). El texto consultado de la circular nombra a Estados Unidos y no nombra a Brasil, e incluye además a los países que la Comisión Europea declare adecuados; por eso Brazil South quedó descartada como región de la voz. Antes de un piloto con datos reales, un abogado revisa avisos de privacidad, consentimientos, plazos, la transmisión internacional de la voz y del texto, la lista vigente de la SIC, la retención de cada proveedor y el contrato con cada uno. Este documento no es un concepto jurídico.

El MVP de la hackatón usa solo datos ficticios.

## Fuentes consultadas

Todas el 12 de diciembre de 2026.

- PostgreSQL, seguridad por fila (RLS): https://www.postgresql.org/docs/current/ddl-rowsecurity.html
- PostgreSQL, `set_config`: https://www.postgresql.org/docs/current/functions-admin.html
- PostgreSQL, funciones SECURITY DEFINER: https://www.postgresql.org/docs/current/sql-createfunction.html
- PostgreSQL, triggers de TRUNCATE: https://www.postgresql.org/docs/current/sql-createtrigger.html
- PostgreSQL, registro de sentencias y parámetros: https://www.postgresql.org/docs/current/runtime-config-logging.html
- openpyxl, advertencia de seguridad: https://openpyxl.readthedocs.io/en/stable/
- OWASP, inyección de fórmulas en CSV: https://community.owasp.org/attacks/CSV_Injection
- MDN, cookies y prefijo `__Host-`: https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie
- WhatsApp Cloud API, firma del webhook: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint
- Azure Speech, datos y privacidad: https://learn.microsoft.com/en-us/azure/ai-foundry/responsible-ai/speech-service/speech-to-text/data-privacy-security
- Anthropic, retención de datos de la API y residencia de datos: https://platform.claude.com/docs/en/manage-claude/api-and-data-retention y https://platform.claude.com/docs/en/manage-claude/data-residency
- Cloudflare, comportamiento de caché por defecto: https://developers.cloudflare.com/cache/concepts/default-cache-behavior/
- GitHub, secrets y redacción en registros: https://docs.github.com/en/actions/concepts/security/secrets
- SIC, Circular Externa 005 de 2017 (copia del normograma de la Cancillería): https://cancilleria.gov.co/normograma/compilacion/docs/circular_superindustria_0005_2017.htm
