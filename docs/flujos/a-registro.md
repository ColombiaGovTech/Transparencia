# Registro del comerciante (flujo A)

El comerciante declara negocio, ubicación, afectación y necesidades, por texto o nota de voz. Sale con un perfil y un QR personal para confirmar futuras entregas, sin aprender una plataforma.

Funciones imprescindibles que cubre: 1 (registro web), 2 (registro conversacional con texto y audio) y 3 (QR único por beneficiario).

## Pasos

1. Inicia por web ligera o por chat.
2. Escribe o envía audio. Si es audio, se transcribe y sigue el mismo flujo que el texto.
3. El sistema extrae los campos: nombre, negocio, ciudad, ubicación, afectaciones y necesidades. Cuando la capacidad de IA está activa, los propone un modelo de lenguaje, y el comerciante los confirma en el paso 5.
4. Pregunta solo por lo obligatorio que falta.
5. Muestra un resumen y el comerciante lo confirma o corrige.
6. Se crea el registro y se genera el QR.
7. Se calcula su puntaje inicial con la información que ya exista en TRAZA.

La voz es solo para el registro inicial. No se construye un asistente de voz: audio entrante, transcripción y el mismo flujo de texto.

```mermaid
flowchart LR
  W[Web ligera] --> X[Extraer campos]
  C[Chat] --> X
  V[Nota de voz] --> T[Transcribir] --> X
  X --> F{¿Falta algo obligatorio?}
  F -- sí --> P[Preguntar solo eso] --> X
  F -- no --> R[Resumen]
  R --> K{¿Confirma?}
  K -- corrige --> X
  K -- sí --> G[Guardar registro] --> Q[Generar QR opaco] --> S[Calcular puntaje inicial]
```

## Canales

Todos los canales llevan al mismo motor de registro, de modo que el resultado no depende de por dónde entró el comerciante.

| Canal | Qué es | Estado en el MVP |
|---|---|---|
| Web ligera | Formulario sin JavaScript, servido por la API (`/api/registro/web`), que carga en celulares de gama baja con conexión lenta (ADR [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md)) | Incluido |
| Chat | Chat web propio sobre el motor de registro (ADR [0004](../adr/0004-canal-conversacional.md)) | Incluido |
| WhatsApp | Adaptador de la WhatsApp Cloud API, la API oficial de Meta, conectado por webhook con clave de idempotencia (ADR [0004](../adr/0004-canal-conversacional.md)) | Se conecta cuando el número esté aprobado |

### Campos del registro y captura de ubicación (issue [05] #13)

- **Obligatorios:** nombre completo (máx. 100), nombre del negocio (máx. 100), ciudad (`Cali`, `Pereira` o `Manizales`), barrio (lista cerrada por ciudad), dirección escrita (máx. 150), al menos una afectación (catálogo cerrado: local destruido o inutilizable, inventario perdido, equipos o herramientas dañados, pérdida de ingresos), teléfono celular colombiano (10 dígitos empezando por `3`, normalizado a `+57XXXXXXXXXX`) y clave de acceso de 6 dígitos con confirmación (sin 6 iguales ni consecutivos).
- **Opcionales:** necesidades (catálogo cerrado: reparación del local, inventario o materia prima, equipos o herramientas, capital de trabajo), detalle libre breve (máx. 500) y documento de identidad (tipo y número, normalizado antes del seudónimo). Si se dejan vacíos, quedan vacíos en la base y no se inventan.
- **Ubicación sin JavaScript:** en la web ligera el comerciante elige un barrio del catálogo por ciudad y escribe su dirección. Cada barrio tiene un punto de referencia ficticio de prueba que se usa únicamente para asignar la zona (malla hexagonal del observatorio) sin mostrar ese punto a ningún actor; la dirección escrita queda como dato del negocio. En chat web y WhatsApp, si llega un punto puntual (latitud/longitud), prevalece sobre el punto de referencia del barrio.

### Identidad, seguridad y borrador del formulario web (issue [05] #13, deuda del #43)

- La identidad sale de `nucleo.sesion.claims_actuales` (la sesión real o, fuera de production, la simulada); el formulario no lee cabeceras de identidad. Quien se registra por su cuenta no tiene sesión: el servidor le fija una identidad nueva de comerciante (identificador aleatorio) en la organización "Registro ciudadano", y el contrato de identidad deja allí su beneficiario, su membresía y su negocio. Ninguna entidad lo ve hasta que una lo toma.
- Este formulario es solo para el registro por cuenta propia. Con sesión de entidad, administrador, consulta o entregador responde 403 con "Use el portal de su entidad", porque el beneficiario quedaría en el padrón de la entidad sin la persona detrás. Un comerciante que ya tiene registro recibe 403 con "Usted ya tiene un registro en TRAZA": un segundo beneficiario le rompería el enlace de acceso.
- El formulario abre con el aviso de tratamiento completo, con su versión, y dice que no envía nada a proveedores de voz ni de lenguaje. La aceptación se pide al final, en el resumen, y sin ella no se guarda nada.
- El CSRF va atado al navegador. El formulario deja la cookie `__Host-traza-formulario` (HttpOnly, Secure, SameSite=Strict) y el token del HTML es el HMAC de su llave, de modo que un token copiado de otro navegador no sirve. Se rechaza además lo que llegue con `Sec-Fetch-Site` distinto de mismo origen o ninguno, o con un `Origin` que no sea el de la propia página. Sin cookies el formulario no se puede enviar.
- El límite público es de 5 envíos por minuto por la IP que entrega `nucleo.limite.ip_cliente`. En production hay que configurar en `appsettings` `red.cabecera_ip_cliente` como `"CF-Connecting-IP"` y `red.proxies_confiables` como `["127.0.0.1/32", "::1/128"]` (Cloudflare Tunnel, nginx y uvicorn en la misma máquina: el origen directo que ve uvicorn es nginx). `X-Forwarded-For` no sirve como cabecera de IP, porque nginx le agrega la dirección al final de lo que traiga el cliente y el primer valor, que es el que se leería, lo escribe quien hace la petición. Sin esa configuración todos los visitantes comparten la IP del proxy y el cupo. Una red que comparte IP pública (por ejemplo una conexión móvil) comparte también esos 5 envíos.
- Entre el resumen y la confirmación el servidor guarda lo declarado y el hash de la clave. Al HTML solo viajan el token y un identificador aleatorio de 128 bits, que solo sirve con la cookie del mismo navegador. El borrador vive 30 minutos en la memoria del proceso (con tope), se descarta al corregir y al confirmar, y nunca guarda la clave en claro. Si venció, la persona vuelve a escribir sus datos.
- El hash de la clave es el de `nucleo.credenciales` y el índice ciego del teléfono, el de `nucleo.seudonimo`, para que la cuenta que se cree después los encuentre sin recalcular. El scrypt corre en el pool de hilos con un cupo propio del formulario, de un cálculo a la vez y separado del cupo de inicio de sesión: quien inunde el formulario no deja sin entrar a los operadores. Si no hay cupo, el resumen responde 503 sin perder lo escrito.
- El resultado de una confirmación se recuerda 5 minutos, sin nombre, teléfono ni documento, para que un envío repetido reciba el mismo QR y la misma zona y no cree otro registro; en un dispositivo compartido el QR de la persona anterior no queda disponible para la siguiente. Dos envíos simultáneos con la misma clave se ordenan.

Tres cosas dependen del núcleo o de identidad y siguen abiertas (pedidos al carril 1):

- El formulario no abre sesión ni crea una cuenta de acceso. La cookie propia que decía "sesión iniciada" se retiró porque nada la validaba. El hash de la clave queda en el contacto cifrado, a la espera de una operación del núcleo que cree la cuenta con teléfono y clave y abra la sesión al confirmar.
- El formulario exige el documento. El beneficiario real no existe sin seudónimo de documento; sin él, el formulario responde con un error junto al campo y no guarda nada. El documento opcional de esta página vuelve a ser posible cuando el núcleo admita beneficiarios sin documento.
- No se detecta un documento ya registrado por otra persona en el registro ciudadano, porque quien se registra solo ve lo suyo. Hace falta una función con permisos propios o un índice único en esa organización.

El canal conversacional recibe el registro del comerciante (texto, audio y la ubicación puntual de su negocio) y, fuera de él, solo notifica. La ubicación del entregador no pasa por él: va por la web móvil del entregador (flujo C). Mientras WhatsApp no esté aprobado, un aviso enviado por el chat web solo llega si el comerciante tiene la página abierta.

## Voz

La nota de voz entra por una interfaz de transcripción con un proveedor gestionado de voz a texto (ADR [0005](../adr/0005-transcripcion-de-audio.md)): Azure AI Speech, de Microsoft, con el recurso en la región East US 2, en Estados Unidos.

- El audio pasa por memoria y no se guarda.
- El aviso previo, descrito más abajo, dice a qué proveedor y a qué país va la voz.
- Escribir es siempre una alternativa.

## Texto y modelo de lenguaje

El texto que el comerciante escribe, o la transcripción de su voz, pasa a un modelo de lenguaje que propone los campos del paso 3. El proveedor es Anthropic, por su API de Claude, con la inferencia solo en Estados Unidos (ADR [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md)).

- Hay un solo aviso previo, antes del primer mensaje del comerciante que se procese. Nombra los dos destinos y sus países: la voz va a Microsoft (Azure AI Speech) y se procesa en Estados Unidos; el texto y la transcripción van a Anthropic, también con inferencia en Estados Unidos. Dice que TRAZA no guarda el audio y que se puede escribir.
- Si el comerciante rechaza el aviso, completa el formulario campo por campo, sin modelo de lenguaje, y el registro resultante es el mismo.
- El documento de identidad no pasa por el modelo: se pide en un campo propio del formulario o del chat web y lo valida el servidor con reglas. WhatsApp no lo pide (ADR [0004](../adr/0004-canal-conversacional.md)).

## Reglas

- El QR contiene un identificador aleatorio y revocable; nunca documento, nombre ni teléfono.
- Fotografiar el QR no debe revelar datos personales.

### Formato y revocación del QR (#24)

- El código son 128 bits de un generador criptográfico en base32 sin relleno: 26 caracteres, mayúsculas y dígitos del 2 al 7. El QR contiene solo ese código, no una dirección web.
- La imagen del QR se genera en el servidor con `segno==1.6.6` (Python puro, licencia BSD-3-Clause) como SVG incrustado directamente en el HTML (sin JavaScript ni dirección de imagen separada), en modo alfanumérico con corrección de error `M` y margen de 4 módulos (`border=4`), servida con `Cache-Control: no-store` en `/api/registro/mi-qr` y `/api/registro/web/mi-qr`.
- La base no guarda el código en claro: guarda su huella HMAC-SHA256, con llave versionada, para resolverlo, y el código cifrado y atado a su fila, para que el comerciante lo vuelva a ver (tabla `identificador_qr`, migración del núcleo 0006).
- Hay un solo QR vigente por beneficiario. Emitir uno nuevo anula el anterior con el motivo "reemplazado por uno nuevo".
- Solo el propio comerciante ve, emite y revoca su QR. Revocar exige un motivo y emite uno nuevo en la misma acción; el revocado queda con fecha, autor y "revocado: (motivo)", y las dos operaciones quedan en la auditoría. Si algo falla, el QR anterior sigue vigente.
- Anular el registro del beneficiario anula su QR; su consulta informa que no tiene un QR vigente y no muestra el anterior.
- Si el registro lo hizo una entidad, el QR se emite la primera vez que el comerciante lo consulta.
- El QR no vence.
- Solo un entregador de la organización del QR, o de una entidad que tomó ese registro ciudadano, lo resuelve. Un código revocado, inexistente o mal formado, y cualquier sesión sin permiso, reciben la misma respuesta. La resolución tiene un límite de 20 por minuto por sesión y 5 por minuto por IP sin sesión (429 con `Retry-After`). Si el QR sirve para una entrega concreta lo decide el escaneo (#19).
- Nada se guarda sin que el comerciante confirme el resumen. Antes de guardar, acepta el aviso de tratamiento de sus datos.
- La extracción de campos es una sugerencia (regla 1): el comerciante es quien confirma.
- Si la capacidad de IA está apagada, el chat pide los campos uno a uno y el registro se completa igual (ADR [0003](../adr/0003-configuracion-y-secretos.md)).
- Un mensaje que el canal reenvía no crea un segundo registro: cada mensaje entrante lleva una clave de idempotencia.
- Si se captura el documento de identidad, se guarda solo como seudónimo; los datos de contacto se cifran por campo (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)).

## Decisión del equipo (ADR 0001 al 0005 y 0011)

La propuesta deja la gestión de consentimiento para después de la hackatón y no fija canal ni proveedores de voz o de lenguaje. Lo siguiente lo añadió el equipo y no está en la propuesta:

- El aviso de tratamiento aceptado antes de guardar, y el aviso previo con el proveedor y el país de la voz y del texto (ADR [0005](../adr/0005-transcripcion-de-audio.md) y [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md)).
- La clave de idempotencia en cada mensaje entrante (ADR [0004](../adr/0004-canal-conversacional.md)).
- El seudónimo del documento y el cifrado por campo de los datos de contacto (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)).
- El formulario web sin JavaScript (ADR [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md)) y el chat web propio (ADR [0004](../adr/0004-canal-conversacional.md)).
- La capacidad de IA que se apaga si falta su llave (ADR [0003](../adr/0003-configuracion-y-secretos.md)).

## Módulos que toca

Registro y canales, Identidad y acceso, Puntaje (recálculo), Auditoría. Ver [arquitectura/vista-general.md](../arquitectura/vista-general.md).

## Criterios de aceptación (resumen)

Los criterios completos van en el issue. Como mínimo: registro completo por chat en una conversación; una nota de voz produce el mismo registro que su equivalente escrito y el audio no queda almacenado; solo se pregunta lo que falta; resumen corregible antes de guardar; el QR decodificado devuelve solo un identificador sin significado; un QR revocado deja de identificar; el mismo mensaje entrante recibido dos veces produce un solo registro; antes de enviar voz o texto, el comerciante ve a qué proveedor y a qué país va; la vista web funciona en un celular de gama baja con conexión lenta.
