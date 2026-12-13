# Vista general de la arquitectura

Arquitectura vigente de TRAZA. Las decisiones de fondo están registradas en los ADR [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) a [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md), todos aceptados el 12 de diciembre de 2026 (índice en [adr/README.md](../adr/README.md)). Este documento y los ADR dicen lo mismo; si alguna vez difieren, se corrige el que se desvió.

Lo que existe hoy en `main` (commit 0273438) es una API FastAPI de demostración con `/api/health` y `/api/hello`, un sitio de demostración en Vite desplegado en Cloudflare Pages y los pipelines de ambos. No hay base de datos, módulos de dominio, interfaz privada ni proceso trabajador; todo eso es la arquitectura que se describe aquí y se construye por issues. El detalle de lo que existe y de lo que cambia está en [despliegue](./despliegue.md).

## Principio

TRAZA es una sola plataforma con cuatro áreas de trabajo: un monolito modular, sin microservicios. El sistema se divide de dos maneras que no se deben confundir:

| División | Criterio | Resultado |
|---|---|---|
| Por sensibilidad del dato (despliegue) | Lo público no maneja datos personales; lo privado sí | Dos piezas desplegables: la interfaz en Pages, con el observatorio público y las áreas con sesión, y la API privada en la VPS |
| Por dominio (código) | Cada flujo de TRAZA toca un conjunto de responsabilidades | Ocho módulos dentro de la API |

## Diagrama de despliegue

```mermaid
flowchart LR
  CIU["Ciudadanía"]
  USR["Comerciante, entidad y entregador"]
  META["WhatsApp Cloud API de Meta"]
  subgraph CF["Cloudflare"]
    PAG["Pages: interfaz estática, observatorio y áreas con sesión"]
    PRX["Proxy y DNS, caché del corte público, TLS en modo Full strict"]
  end
  subgraph VPS["VPS arm64 con systemd"]
    NGX["Nginx en el puerto 443 con certificado de origen"]
    API["API FastAPI, monolito modular"]
    WRK["Proceso trabajador, mismo código"]
    DB[("PostgreSQL con PostGIS, sin puerto público")]
  end
  subgraph EXT["Proveedores externos"]
    VOZ["Voz a texto: Azure AI Speech, East US 2"]
    LLM["Modelo de lenguaje: Claude de Anthropic, inferencia en EE. UU."]
  end
  BKP["Respaldos fuera de la VPS"]
  CIU --> PAG
  CIU -->|"GET de agregados, sin sesión"| PRX
  USR --> PAG
  USR -->|"HTTPS con CORS y credenciales"| PRX
  META -.->|"webhook con idempotencia"| PRX
  PRX --> NGX
  NGX -->|"/api"| API
  API --> DB
  WRK --> DB
  API -->|"audio en memoria"| VOZ
  API -->|"extracción de campos"| LLM
  WRK -->|"encabezados y formas de celdas"| LLM
  API -->|"notificaciones"| META
  DB -->|"pg_dump"| BKP
```

La línea punteada del webhook indica que el adaptador de WhatsApp se conecta cuando el número esté aprobado; el MVP usa un chat web propio sobre el mismo motor de registro.

| Pieza | Dónde | Qué maneja | Por qué ahí |
|---|---|---|---|
| Observatorio público | Cloudflare Pages (`ci-frontend` y `cd-frontend`) | Solo cifras agregadas por zona, sin sesión ni credenciales | La regla 4 se cumple por construcción: el observatorio solo lee cortes agregados y el paquete estático no lleva datos personales |
| Áreas con sesión (comerciante, entidad y entregador) | Cloudflare Pages, en la misma aplicación que el observatorio ([ADR 0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md)) | Sesiones de comerciante, entidad y entregador, con los datos que la API entrega según el rol | Una sola interfaz y un solo pipeline; el dato personal llega por la API, que exige sesión y lo filtra por fila |
| Formulario de registro sin JavaScript | VPS, servido por la API | Registro del comerciante desde celulares de gama baja | HTML generado en el servidor: carga con poca memoria y poca conectividad y no depende de un paquete de JavaScript |
| API | VPS, una unidad de systemd por entorno | Toda la lógica de dominio, en ocho módulos | Una sola API con módulos internos |
| Proceso trabajador | VPS, segunda unidad de systemd por entorno, con el mismo código | Importaciones grandes por partes, recálculo masivo del puntaje, regeneración periódica de agregados | Una importación larga no cabe en una petición HTTP |
| PostgreSQL con PostGIS | VPS, sin puerto público | Datos, permisos por fila, auditoría, agregados y cola de trabajos | Las reglas 4, 5 y 6 se hacen cumplir en la base |
| Proveedores externos | Fuera de la VPS | Voz a texto, modelo de lenguaje para la extracción y canal de WhatsApp | Cada uno detrás de una interfaz por capacidad; las capacidades de IA quedan apagadas si falta su llave |

Las rutas públicas de agregados responden desde la API con CORS sin credenciales y solo a los orígenes de Pages que figuran en la configuración, sin `Set-Cookie` y con una regla de caché de Cloudflare que guarda el corte durante el intervalo (ADR [0010](../adr/0010-actualizacion-en-vivo.md)). Las rutas privadas responden CORS con credenciales solo a los orígenes permitidos: la interfaz y la API están en orígenes distintos (ADR [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md)).

Los entornos se despliegan así: staging, solo en cada merge a `main`; production, a mano y con aprobación del Environment ([despliegue](./despliegue.md)).

## Diagrama de módulos y proceso trabajador

```mermaid
flowchart TB
  subgraph PROC["Proceso de la API"]
    RC["Registro y canales"]
    IA["Identidad y acceso"]
    IN["Ingesta"]
    CO["Conciliación"]
    PU["Puntaje"]
    JE["Jornadas y entregas"]
    OB["Observatorio"]
    AU["Auditoría"]
    BUS(["Eventos internos"])
  end
  DB[("PostgreSQL: tablas de cada módulo y cola de trabajos")]
  subgraph TRAB["Proceso trabajador, mismo código"]
    TIN["Importaciones grandes por partes"]
    TPU["Recálculo masivo de puntajes"]
    TOB["Regeneración periódica de agregados"]
  end
  RC -->|"funciones públicas"| IA
  JE -->|"funciones públicas"| IA
  IN -->|"funciones públicas"| CO
  RC -->|"conteos por zona"| OB
  JE -->|"conteos por zona"| OB
  RC -->|"beneficiario registrado"| BUS
  IN -->|"importación guardada"| BUS
  CO -->|"coincidencia resuelta"| BUS
  JE -->|"entrega cambió de estado"| BUS
  BUS --> PU
  BUS --> AU
  PROC -->|"escribe y encola trabajos"| DB
  TRAB -->|"toma trabajos con SKIP LOCKED"| DB
```

El proceso trabajador carga los mismos módulos que la API y toma trabajos de una cola que vive en PostgreSQL, sin un broker adicional. PostgreSQL documenta `SKIP LOCKED` para que varios consumidores lean una tabla tipo cola sin bloquearse entre sí.

## Módulos

| Módulo | Responsabilidad | Flujos |
|---|---|---|
| Identidad y acceso | Organizaciones, usuarios, roles, entregadores, QR opaco, consentimientos, seudónimos del documento y cifrado de campos | Todos |
| Registro y canales | Motor de conversación único, formulario sin JavaScript, chat web, adaptador de WhatsApp, transcripción de audio y extracción de campos del comerciante | A |
| Ingesta | Detección, lectura, extracción, mapeo, normalización y validación de archivos | B |
| Conciliación | Reglas exactas y comparación difusa, tres bandas de coincidencia con umbrales visibles, revisión humana | B |
| Puntaje | Probabilidad de recepción previa por tipo de apoyo y periodo, con motivos | Transversal |
| Jornadas y entregas | Jornadas, asignación, escaneo, estados, confirmación alternativa, posición del entregador | C |
| Auditoría | Bitácora que solo admite inserciones: quién hizo qué y cuándo | Todos |
| Observatorio | Agregados por zona con umbral de anonimización, corte publicado y mapa | D |

### Qué módulo toca cada flujo

| Flujo | Registro y canales | Identidad y QR | Ingesta | Conciliación | Puntaje | Jornadas y entregas | Auditoría y permisos | Observatorio |
|---|---|---|---|---|---|---|---|---|
| A · Registro | x | x | | | recálculo | | x | |
| B · Ingesta | | | x | x | recálculo | | x | |
| Puntaje | | | | entrada | x | entrada | x | |
| C · Jornada | | escaneo | | | orden de la lista | x | x | |
| D · Observatorio | | | | | | lectura | x | x |

Auditoría y permisos tocan todos los flujos, por eso se construyen primero.

### Fronteras entre módulos

- Ningún módulo consulta las tablas de otro: llama sus funciones públicas. Cada tabla pertenece a un solo módulo, que es el único que la escribe.
- Los cambios que interesan a otros módulos se comunican como eventos internos: "la entrega X cambió de estado", "la coincidencia Y se confirmó", "la importación Z se guardó", "el beneficiario W se registró". El puntaje se recalcula escuchando esos eventos.
- Un evento se publica dentro de la misma transacción que el cambio que lo origina. Cuando afecta a muchos beneficiarios, como una importación, su manejador encola el recálculo para el proceso trabajador.
- Los módulos se hablan dentro del mismo proceso, no por HTTP.
- Una prueba en CI falla si un módulo importa los internos de otro.
- Cada módulo tiene su carpeta con rutas, lógica, migraciones SQL numeradas y pruebas.

## Tecnología

| Capa | Elección | Licencia verificada | ADR |
|---|---|---|---|
| API | Python con FastAPI y Pydantic | MIT | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) |
| Servidor de la API | uvicorn, fijado en 0.56.0 en `main` | BSD-3-Clause | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) |
| Acceso a datos | psycopg 3 con SQL explícito, sin ORM | LGPL-3.0 | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) |
| Base de datos | PostgreSQL con PostGIS | No aplica | [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) |
| Extracción con modelos de lenguaje | DELM | MIT | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) |
| Modelo de lenguaje | Claude de Anthropic por API, con inferencia solo en Estados Unidos | Servicio gestionado | [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) |
| Lectura de XLSX | openpyxl | MIT | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) |
| Comparación difusa | rapidfuzz | MIT | [0006](../adr/0006-conciliacion-de-registros.md) |
| Voz a texto | Azure AI Speech, transcripción rápida, región East US 2 | Servicio gestionado | [0005](../adr/0005-transcripcion-de-audio.md) |
| Mapas | Leaflet | BSD-2-Clause | [0009](../adr/0009-mapas-y-graficas.md) |
| Gráficas | Chartist, solo barras y líneas | MIT o WTFPL | [0009](../adr/0009-mapas-y-graficas.md) |
| Interfaz (observatorio y áreas con sesión) | Vite | MIT | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md) |
| Tiempo real | Server-Sent Events de FastAPI y LISTEN/NOTIFY de PostgreSQL | No aplica | [0010](../adr/0010-actualizacion-en-vivo.md) |

Las licencias salen de los metadatos de PyPI y npm consultados el 12 de diciembre de 2026. psycopg es LGPL: se usa como dependencia sin modificarla. `main` ya fija `fastapi` 0.168.0 y `uvicorn` 0.56.0 en `src/requirements.txt`; las demás versiones se fijan en el primer issue de la API y de la interfaz que las use, después de verificarlas. En sus versiones vigentes, FastAPI y rapidfuzz exigen Python 3.11 o superior; psycopg, Pydantic y DELM, 3.10; openpyxl, 3.8. El mínimo del proyecto es 3.11.

## Canal conversacional

El módulo Registro y canales expone un motor de conversación único: recibe un mensaje normalizado (texto, audio o ubicación puntual, con su identificador) y responde. Cada canal es un adaptador y todos producen el mismo registro (ADR [0004](../adr/0004-canal-conversacional.md)).

El MVP usa un chat web propio, servido por la plataforma privada. Es un canal de TRAZA con la misma lógica de registro que los demás. El adaptador de WhatsApp Cloud API entra por un webhook de la API y se activa por configuración cuando el número esté aprobado; sin esa configuración queda apagado y la aplicación sigue funcionando. Las reglas del adaptador:

- La firma del encabezado `X-Hub-Signature-256` se verifica sobre el cuerpo sin procesar con el secreto de la aplicación, antes de interpretar el JSON.
- Meta reintenta la entrega durante siete días, puede duplicar notificaciones y pide que el servidor elimine los duplicados. El adaptador guarda el identificador de cada mensaje con una restricción de unicidad en la base y responde 200; un mensaje repetido no se procesa de nuevo. No supone que llegue el teléfono del remitente.
- WhatsApp no pide el documento de identidad: la política de la plataforma prohíbe solicitar esos números. El documento se captura en el formulario web o en el chat web.
- El canal recibe el registro del comerciante (texto, audio y la ubicación puntual de su negocio) y, fuera de él, solo notifica. Fuera de la ventana de 24 horas que abre cada mensaje de la persona solo se pueden enviar plantillas aprobadas, sin datos personales y con el consentimiento del comerciante.
- La ubicación del entregador va por su web móvil, con permiso explícito.

La documentación oficial describe el mensaje entrante de ubicación (latitud, longitud, nombre, dirección y URL) para una ubicación que la persona envía de forma puntual. No documenta la ubicación en vivo, y la referencia de mensajes no soportados enumera `location` entre sus tipos sin explicar el caso. Por eso nada del MVP depende de que la API entregue actualizaciones de ubicación en vivo. Su comportamiento ante una ubicación en vivo está sin verificar y se prueba con un número real aprobado. Mientras el número no esté aprobado, el aviso de proximidad del paso 7 del guion solo llega si el comerciante tiene abierto el chat web.

## Voz y extracción

| Capacidad | Qué sale de la plataforma | Qué no sale | Controles |
|---|---|---|---|
| Voz a texto (Azure AI Speech, transcripción rápida, recurso en la región East US 2) | La nota de voz del comerciante, en una petición que la API arma en memoria con la configuración regional es-CO | El audio no se escribe en disco, ni en la base ni en los registros, y el proveedor documenta que no lo guarda | Aviso previo que nombra a qué proveedores y a qué países van la voz y el texto; escribir siempre es una alternativa; la transcripción se guarda como mensaje de la conversación y la auditoría registra el proveedor y la duración, sin contenido |
| Extracción de campos en archivos de entidades (DELM con Claude de Anthropic) | Encabezados, valores de catálogo y la forma de cada celda (dígitos como 9, letras como a o A) | Documento, nombre, teléfono y contenido personal de las celdas | La IA propone y una persona confirma; apagada si falta la llave |
| Extracción de campos en el registro del comerciante (DELM con Claude de Anthropic) | El texto que el comerciante escribe o la transcripción de su voz, después del aviso previo | El documento: se pide en un campo propio del formulario o del chat web y lo valida el servidor con reglas | El comerciante confirma el resumen antes de guardar; inferencia solo en Estados Unidos; apagada si falta la llave |
| WhatsApp Cloud API | Mensajes del chat y notificaciones por plantilla | Datos personales en las plantillas | Firma del webhook, idempotencia y consentimiento |

La transcripción cuesta 0,36 USD por hora de audio a precio de lista en el nivel de transcripción rápida (API de precios minoristas de Azure, consultada el 12 de diciembre de 2026): una nota de voz de un minuto cuesta 0,006 USD. La misma API lista un medidor promocional de 0,10 USD por hora desde el 1 de septiembre de 2026; la página oficial de precios no lo describe y no se sabe si aplica ni hasta cuándo. Azure lista es-CO para ese nivel, documenta que no guarda el audio ni la transcripción y procesa en la región o la zona de datos del recurso. East US 2 admite la transcripción rápida; la voz sale de Colombia hacia Estados Unidos, una transmisión internacional que exige el aviso previo, a un país que figura en la lista de nivel adecuado de la SIC. Brazil South, que no figura, quedó como alternativa descartada. Ninguna fuente consultada publica el error de transcripción en español colombiano: antes de abrir el registro por voz se mide la tasa de error de palabras con audios ficticios. El reemplazo previsto, detrás de la misma interfaz, es `gpt-transcribe` de OpenAI (ADR [0005](../adr/0005-transcripcion-de-audio.md)).

El modelo de lenguaje es Claude de Anthropic por API, con inferencia solo en Estados Unidos (`inference_geo` en `us`, a 1,1 veces la tarifa estándar). Dos páginas oficiales de Anthropic dan plazos de retención distintos para las entradas y salidas (sin retención por defecto, según la página de la API; borrado en 30 días, según el centro de privacidad) y el contenido que los sistemas de seguridad marcan puede conservarse hasta 2 años; la retención cero se solicita antes de un piloto con datos reales. Un solo aviso previo nombra los dos destinos, Microsoft y Anthropic, y sus países (ADR [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md)).

## Mapas y gráficas

El mapa usa Leaflet 1.9.4, tanto en el observatorio público como en la interfaz privada; la versión 2.0 sigue en beta y no se usa. La geometría y las cifras viajan por separado (ADR [0009](../adr/0009-mapas-y-graficas.md)):

- Las zonas son celdas hexagonales que genera la base con PostGIS y guarda en una tabla de zonas, cada una con un identificador estable. La malla cubre toda el área de la ciudad que atiende TRAZA, haya o no registros: si solo tuviera celdas con registros, la existencia de una celda diría dónde hay negocios. PostGIS asigna cada negocio a su zona al registrarlo o importarlo; la ubicación exacta no sale de la base.
- La geometría es un GeoJSON por ciudad, con el identificador de zona como única propiedad y coordenadas en WGS84 de 6 decimales. Un script exporta la malla de la base y el archivo se versiona en `frontend/`; Vite le pone el hash del contenido en el nombre y Cloudflare Pages lo sirve con `Cache-Control: public, max-age=31536000, immutable`, fijado en `frontend/public/_headers`. No lleva cifras, y una prueba comprueba que sus identificadores son los de la tabla de zonas.
- Las cifras son un JSON aparte, el corte vigente que sirve la API, y el navegador las une a la geometría por el identificador de zona.
- Hay una capa pública (afectación, necesidad y cobertura) en el observatorio y una capa privada de operación logística (entregadores, rutas y entregas) que solo existe en las áreas con sesión, con permisos por fila; el ADR [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md) deja pendiente cargar ese código por separado para que el observatorio no lo incluya.
- Las gráficas usan Chartist, con solo barras y líneas, y todas pasan por un solo módulo de la interfaz para que cambiar de librería cueste un archivo.
- Debajo de cada mapa hay una tabla por ciudad, con una fila por zona y las mismas cifras; las celdas suprimidas dicen "menos de 5". El color no es el único canal de información.
- El tamaño de celda es un parámetro de la migración que genera la malla; celdas pequeñas dejan más zonas por debajo del umbral de anonimización (ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md)).
- El fondo son teselas de OpenStreetMap con atribución visible mientras el uso sea el de la demostración; la dirección de las teselas es configuración y se cambia por un proveedor con contrato para producción.

## Actualización en vivo

| Pieza | Cómo se actualiza | Por qué así |
|---|---|---|
| Observatorio público | El proceso trabajador regenera los agregados con un intervalo configurable, corre la prueba de reidentificación y, si pasa, guarda el corte con su fecha; si falla, queda el último corte válido. La API lo sirve en una ruta pública con `Cache-Control: public`, `max-age` igual al intervalo y sin `Set-Cookie`, y una regla de caché de Cloudflare sobre esa ruta lo guarda en el borde. Sin conexión persistente | Cada cifra pública debe pasar la prueba del ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md) antes de salir, y una conexión por visitante cargaría la VPS con un número que el equipo no controla. Cloudflare no guarda JSON por defecto, así que sin la regla cada visitante llegaría a la VPS |
| Mapa operativo privado | Server-Sent Events desde la API, alimentados por LISTEN/NOTIFY de PostgreSQL, con sondeo como respaldo | Lo ven pocas personas autenticadas y el flujo siempre va del servidor al navegador |

El intervalo inicial es de 60 segundos para la demostración con datos ficticios; con datos reales lo fija el responsable de privacidad, porque determina cuántos cambios caben entre dos cortes. Una cifra del observatorio puede tener hasta dos intervalos de antigüedad: uno de generación y otro de caché; esto se mide en staging. La página pública muestra la fecha del corte (ADR [0010](../adr/0010-actualizacion-en-vivo.md)).

Desviación respecto de la propuesta: la propuesta pide que al confirmar una entrega el observatorio refleje el cambio, y con cortes lo refleja en el siguiente corte. Con el intervalo inicial de 60 segundos, el cambio aparece como máximo 120 segundos después de la confirmación; si el guion de la demostración exige menos, se baja el intervalo con datos ficticios. La regla de caché de Cloudflare vive en el panel y está descrita en [despliegue](./despliegue.md).

El flujo del mapa operativo:

1. Cada módulo emite su aviso con `pg_notify` dentro de la misma transacción que el cambio: PostgreSQL lo entrega solo cuando la transacción se confirma y lo descarta si se revierte. El aviso lleva tipo de evento, identificadores opacos y marca de tiempo, y debe ocupar menos de 8000 bytes; nunca lleva datos personales ni coordenadas.
2. La API mantiene una conexión de PostgreSQL dedicada, fuera del pool y en modo autocommit, que solo ejecuta `LISTEN`. psycopg 3 entrega las notificaciones con `Connection.notifies()`.
3. La API reenvía el aviso solo a los flujos cuya sesión pertenece a la organización del evento, y la interfaz vuelve a pedir el dato por la API normal, bajo los permisos por fila: la base decide qué ve cada entidad.
4. FastAPI incluye `EventSourceResponse` desde la versión 0.135.0, con un comentario de mantenimiento cada 15 segundos, `Cache-Control: no-cache` y `X-Accel-Buffering: no`, que evita el almacenamiento intermedio en Nginx.
5. Las notificaciones no se guardan. Si cae la conexión de escucha, los avisos emitidos entretanto se pierden; al reconectar, la API envía a todos los flujos un aviso de resincronización y las interfaces recargan. El navegador reconecta solo cuando el flujo se cierra y, si no logra abrirlo, la interfaz consulta por sondeo cada 15 segundos.
6. Cada pestaña abre un solo flujo y recibe por él todos los tipos de evento.

La respuesta de Cloudflare ante `text/event-stream` y el flujo detrás del Nginx real con una conexión abierta de más de 60 segundos se prueban en staging antes de depender de ellos.

## Cuándo se separaría un servicio

Ninguno de estos casos es necesario para el MVP. Quedan escritos para que la decisión no se tome por costumbre.

| Candidato | Razón para separarlo | Mientras tanto |
|---|---|---|
| Observatorio público | Ya está separado: estático y de solo lectura | Así queda |
| Procesamiento de archivos grandes | Lotes largos, con costo de IA y reintentos | Proceso trabajador con el mismo código y la misma base |
| Webhook del canal conversacional | Debe responder rápido y tolerar reintentos del proveedor | Una ruta más de la API, con clave de idempotencia |

## Decisiones tomadas

El documento de producto dejó once decisiones técnicas al equipo; el ADR [0003](../adr/0003-configuracion-y-secretos.md) agrega la de configuración y secretos y el ADR [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) la del modelo de lenguaje y el ADR [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md) la de la interfaz única. Todas están aceptadas desde el 12 de diciembre de 2026.

| Decisión | Qué se decidió | ADR |
|---|---|---|
| Arquitectura | Monolito modular de ocho módulos con proceso trabajador del mismo código; interfaz única en Pages, con el observatorio y las áreas con sesión, y API en la VPS | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md) |
| Frontend y web móvil | Interfaz Vite única en Pages, con el observatorio público y las áreas con sesión; formulario de registro sin JavaScript servido por la API; el entregador usa la web móvil | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md) |
| Backend y datos | API en Python con FastAPI y Pydantic; psycopg 3 con SQL explícito; PostgreSQL con PostGIS, RLS forzado, migraciones SQL por módulo y nada se borra | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) |
| Configuración y secretos | `appsettings.json` generado por el CD con permisos 600; toda llave como secret del Environment; validación al arrancar; IA apagada sin llave; gitleaks en el CI | [0003](../adr/0003-configuracion-y-secretos.md) |
| Canal conversacional | Chat web propio en el MVP; adaptador de WhatsApp Cloud API por webhook con idempotencia cuando el número esté aprobado; el canal recibe el registro y, fuera de él, solo notifica | [0004](../adr/0004-canal-conversacional.md) |
| Transcripción de audio | Interfaz por capacidad con un proveedor gestionado de voz a texto (Azure AI Speech, región East US 2); el audio pasa por memoria y no se guarda; aviso previo; escribir siempre es alternativa | [0005](../adr/0005-transcripcion-de-audio.md) |
| Extracción de documentos | DELM dentro de la API y del proceso trabajador | [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) |
| Conciliación | En el servidor y sin modelo de lenguaje: reglas exactas sobre seudónimo del documento y teléfono normalizado, más rapidfuzz sobre nombre del negocio, representante y dirección, con la distancia entre ubicaciones y los identificadores de la fuente como señales de apoyo; tres bandas con umbrales configurables y visibles; toda vinculación la confirma una persona | [0006](../adr/0006-conciliacion-de-registros.md) |
| Cálculo del puntaje | Combinación probabilística de evidencias independientes por beneficiario, tipo de apoyo y periodo; pesos iniciales configurables; recálculo por eventos; nunca excluye; la entidad ve el detalle de sus evidencias y una línea agregada de las de otras entidades | [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md) |
| Umbral de anonimización | k mayor o igual a 5 personas distintas por zona con supresión secundaria, calculado en la base; prueba automática de reidentificación por diferencia antes de publicar | [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md) |
| Mapas y gráficas | Leaflet con zonas hexagonales; GeoJSON por ciudad redondeado a 6 decimales, versionado en `frontend/` y servido por Pages con caché inmutable; cifras separadas de la geometría; gráficas con Chartist; tabla equivalente debajo de cada mapa | [0009](../adr/0009-mapas-y-graficas.md) |
| Actualización en vivo | Agregados regenerados periódicamente y servidos con una regla de caché de Cloudflare; mapa operativo por SSE con LISTEN/NOTIFY y sondeo de respaldo | [0010](../adr/0010-actualizacion-en-vivo.md) |
| Modelo de lenguaje | Claude de Anthropic por API a través de DELM, con inferencia solo en Estados Unidos; un aviso previo nombra proveedor y país; retención cero antes de un piloto con datos reales | [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) |

### Decisiones del equipo que no están en la propuesta

La propuesta de TRAZA no pide lo que sigue. Son decisiones del equipo y cada una remite a donde se decide:

- Seudónimo HMAC del documento con llave versionada, permisos por fila forzados y datos de contacto cifrados por campo (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)); bitácora que solo admite inserciones (control 7 de [seguridad y privacidad](./seguridad-y-privacidad.md)).
- Claves de idempotencia del webhook de WhatsApp (ADR [0004](../adr/0004-canal-conversacional.md)).
- Aviso previo que nombra proveedores y países de la voz y del texto (ADR [0005](../adr/0005-transcripcion-de-audio.md) y [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md)).
- Forma de las celdas, con dígitos como 9 y letras como a o A, como único dato de las celdas que ve el modelo de lenguaje en archivos de entidades (tabla de voz y extracción de este documento).
- Clase del cruce entre entidades, "posible duplicado" o "posible complemento" (ADR [0006](../adr/0006-conciliacion-de-registros.md)).
- Periodo por programa y combinación noisy-OR de las evidencias del puntaje (ADR [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md)).
- Mínimo de 5 personas distintas por zona con supresión secundaria (ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md)).
- Zonas hexagonales (ADR [0009](../adr/0009-mapas-y-graficas.md)).
- Cortes periódicos del observatorio, que cambian el criterio de actualización de la propuesta (ADR [0010](../adr/0010-actualizacion-en-vivo.md)).

## Fuentes consultadas

Todas el 12 de diciembre de 2026. Los ADR citan además sus propias fuentes.

- Webhooks de WhatsApp Cloud API (firma, reintentos y duplicados): https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint
- Mensaje de ubicación entrante: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/location/
- Mensajes no soportados: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/unsupported/
- Ventana de atención de 24 horas y plantillas: https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages
- Azure Speech, idiomas (es-CO): https://learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support?tabs=stt
- Azure Speech, datos y privacidad: https://learn.microsoft.com/en-us/azure/ai-foundry/responsible-ai/speech-service/speech-to-text/data-privacy-security
- Azure Speech, regiones: https://learn.microsoft.com/en-us/azure/ai-services/speech-service/regions
- Azure Speech, transcripción rápida: https://learn.microsoft.com/en-us/azure/ai-services/speech-service/fast-transcription-create
- Precios de Azure (API de precios minoristas): https://prices.azure.com/api/retail/prices
- Anthropic, retención de datos de la API: https://platform.claude.com/docs/en/manage-claude/api-and-data-retention
- Anthropic, retención comercial: https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data
- Anthropic, residencia de datos: https://platform.claude.com/docs/en/manage-claude/data-residency
- SIC, Circular Externa 005 de 2017 (copia del normograma de la Cancillería): https://cancilleria.gov.co/normograma/compilacion/docs/circular_superindustria_0005_2017.htm
- Cloudflare, comportamiento de caché por defecto y reglas de caché: https://developers.cloudflare.com/cache/concepts/default-cache-behavior/ y https://developers.cloudflare.com/cache/how-to/cache-rules/settings/
- Cloudflare Pages, encabezados `_headers` y límites: https://developers.cloudflare.com/pages/configuration/headers/ y https://developers.cloudflare.com/pages/platform/limits/
- FastAPI, Server-Sent Events: https://fastapi.tiangolo.com/tutorial/server-sent-events/
- psycopg 3, notificaciones: https://www.psycopg.org/psycopg3/docs/advanced/async.html
- PostgreSQL, NOTIFY: https://www.postgresql.org/docs/current/sql-notify.html
- PostgreSQL, SELECT y SKIP LOCKED: https://www.postgresql.org/docs/current/sql-select.html
- DELM: https://pypi.org/project/delm/ y https://center-for-applied-ai.github.io/delm/
- Metadatos de paquetes (licencia y versión mínima de Python): https://pypi.org/pypi/fastapi/json, https://pypi.org/pypi/psycopg/json, https://pypi.org/pypi/rapidfuzz/json, https://pypi.org/pypi/openpyxl/json
- Leaflet: https://leafletjs.com/
