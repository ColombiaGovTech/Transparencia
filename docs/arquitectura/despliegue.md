# Despliegue

Estado real del despliegue en `main` (commit 0273438, PR #8), estado objetivo de TRAZA y cambios que este exige a los pipelines del repositorio. Las decisiones están en los ADR [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0002](../adr/0002-postgresql-con-permisos-en-la-base.md), [0003](../adr/0003-configuracion-y-secretos.md), [0010](../adr/0010-actualizacion-en-vivo.md) y [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md), aceptados el 12 de diciembre de 2026; el [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) agrega la llave del modelo de lenguaje.

## Estado objetivo

| Pieza | Dónde | Cómo se despliega |
|---|---|---|
| Interfaz: observatorio público y áreas con sesión | Cloudflare Pages, rama `main` para production y rama `staging` para staging | `ci-frontend.yml` y `cd-frontend.yml`; el GeoJSON de las zonas y `public/_headers` viajan en el build. Interfaz y API se publican por separado: la API acepta como origen la interfaz de su entorno |
| API | VPS: unidad de systemd por entorno, en `127.0.0.1` (puerto 3001 en production, 5001 en staging) | `ci-api.yml` y `cd-api.yml`, que ya despliegan la API FastAPI de demostración y se amplían |
| Proceso trabajador | VPS: segunda unidad de systemd por entorno, con el mismo código | Lo instala `transparencia-deploy` junto con la unidad de la API |
| PostgreSQL con PostGIS | VPS: un clúster con una base por entorno, sin puerto público | Aprovisionamiento una sola vez; migraciones en el CD |
| Nginx | VPS: puerto 443 con certificado de origen de Cloudflare; enruta por `server_name` | `transparencia-deploy` |
| Regla de caché del corte público | Cloudflare, sobre la ruta pública de la API | Panel de Cloudflare; se describe más abajo |
| Respaldos | Fuera de la VPS | Tarea programada en la VPS que cifra y copia |

Staging y production comparten la VPS y se separan por base de datos, directorio, unidades de systemd, secrets del GitHub Environment, nombre de host y puerto local.

El camino de una petición privada: el navegador llega a Cloudflare, que lo atiende en modo Full (strict) y lo reenvía por HTTPS al puerto 443 de la VPS. Nginx reenvía `/api` y las rutas del formulario de registro sin JavaScript a la API. Un sitio por defecto cierra la conexión ante cualquier otro nombre de host, de modo que una petición directa a la IP no llega a ninguna aplicación.

La interfaz de Pages consulta la API desde otro origen. La API responde CORS solo a los orígenes de Pages que figuran en `cors.allowedOrigins` (`CORS_ALLOWED_ORIGINS` de cada Environment), con el origen exacto: con `*` no hay credenciales. Las rutas públicas de agregados se piden sin credenciales; las privadas se piden con `credentials: "include"` y la API les responde `Access-Control-Allow-Credentials: true`, que hoy `src/app/cors.py` agrega a todo origen permitido que no sea `*` ([ADR 0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md)). La interfaz toma la dirección de la API de la variable de build `VITE_API_BASE_URL`, que en cada entorno apunta a la API de ese entorno.

## Ramas, entornos y aprobaciones

- `main` exige un PR, no pide aprobación humana y usa cola de merge.
- Staging se despliega solo en cada merge a `main`. Production se despliega a mano y espera la aprobación del Environment.

Los workflows de hoy no automatizan staging ni piden aprobación en production: `cd-api.yml` y `cd-frontend.yml` corren solo por `workflow_dispatch`, para staging y para production, y toman el artefacto del `run_id` indicado o del último CI exitoso de `main`. Los cambios:

| Tema | Hoy | Cambio |
|---|---|---|
| Staging | Manual | Cada CD de staging se dispara cuando el CI correspondiente termina bien sobre `main` (por ejemplo con el evento `workflow_run`) y despliega el artefacto de esa ejecución |
| Production | Manual. El README indica que los revisores requeridos del Environment se pueden activar; no consta si lo están | Sigue siendo manual (`workflow_dispatch`) y el Environment `production` exige revisores: el job no accede a los secrets hasta que alguien aprueba |
| Cola de merge | `ci-api.yml` y `ci-frontend.yml` escuchan `push`, `pull_request` y `workflow_dispatch` | GitHub exige el evento `merge_group` en los workflows que hacen de check; sin él, el check requerido no se reporta y el merge falla ([cola de merge](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)). Se agrega `merge_group` a los dos CI |
| Concurrencia | `cd-api.yml` define un grupo por entorno sin cancelar los despliegues en curso; `cd-frontend.yml` no define ninguno | Se agrega el mismo grupo a `cd-frontend.yml`, porque con staging automático dos merges seguidos lanzan dos despliegues |

## Lo que existe hoy

Leído del repositorio en el commit 0273438 de `main` (12 de diciembre de 2026).

| Pieza | Pipeline | Destino | Entornos |
|---|---|---|---|
| Interfaz (Vite) | `ci-frontend.yml` instala con `npm ci` (Node 24), compila y publica el artefacto `frontend-build`; `cd-frontend.yml` despliega a mano con Wrangler | Cloudflare Pages | staging y production por rama de Pages (`staging` y `main`) |
| API FastAPI de demostración (solo `/api/health` y `/api/hello`) | `ci-api.yml` instala `src/requirements.txt` con Python 3.13, importa `app.main` y empaqueta `src/` como artefacto `api-source`; `cd-api.yml` despliega a mano por SSH | VPS con systemd y Nginx | production en el puerto local 3001, staging en el 5001 |

Otros hechos del repositorio que el cambio toca:

- `src/requirements.txt` fija `fastapi==0.168.0` y `uvicorn==0.56.0`, sin archivo de bloqueo.
- `cd-api.yml` descarga el artefacto, genera `appsettings.json`, copia `src/` con `rsync --delete` a `/opt/transparencia-api-staging/src` o `/opt/transparencia-api-production/src` (excluye `venv`, `.venv` y cachés), crea o actualiza con `python3 -m venv` un entorno virtual por entorno, instala `requirements.txt`, ejecuta `transparencia-deploy` con `sudo` y consulta `/api/health` hasta 15 veces.
- `transparencia-deploy.sh` escribe la unidad de systemd con `uvicorn app.main:app --host 127.0.0.1` y el puerto local del entorno (3001 en production, 5001 en staging), con `NoNewPrivileges`, `PrivateTmp`, `ProtectSystem=full`, `ProtectHome` y `APPSETTINGS_PATH`.
- Nginx escucha en el puerto 8000 sin TLS (`NGINX_LISTEN_PORT` vale 8000 por defecto en `cd-api.yml` y en `transparencia-deploy.sh`). Un solo sitio sirve a los dos entornos con el mismo `server_name` (`api.arkoiot.com,hackathon.arkoiot.com` por defecto) y escoge el puerto local según el encabezado `Origin`: `https://staging.transparencia-1ih.pages.dev` va al 5001 y los demás orígenes, y las peticiones sin `Origin`, van al 3001. El sitio fija `Upgrade` y `Connection "upgrade"` en todas las peticiones, con `proxy_read_timeout 60s`.
- `bootstrap-vps.sh` instala `python3`, `python3-venv`, `python3-pip` y Nginx (ya no instala Node.js), crea el usuario de despliegue y abre 80 y 443 solo si ufw está activo.
- Solo `DATABASE_URL` sale de un secret hacia `appsettings.json`; el resto de la configuración sale de las variables del Environment, que ganan sobre los secrets cuando una clave existe en ambos. `APPSETTINGS_OVERRIDES` admite cualquier clave. El archivo queda con permisos 600 y el paso que lo genera imprime solo los nombres de sus claves.
- `src/app/config.py` relee `appsettings.json` en cada petición si cambia su fecha de modificación.
- Ambos CI conservan los artefactos 7 días (`retention-days: 7`) y definen `GIT_DEFAULT_HASH: sha256`.

## Cambios que TRAZA exige a los pipelines

| Archivo | Hoy | Cambio |
|---|---|---|
| `ci-api.yml` | Python 3.13, `pip install -r src/requirements.txt`, importación de `app.main` y empaquetado de `src/` | Versión de Python fijada en un archivo del repositorio, la misma de la VPS y 3.11 o superior; instalación desde un archivo de bloqueo; lint, tipos y pruebas; PostgreSQL con PostGIS como servicio del job; migraciones desde una base vacía; pruebas de políticas con el rol de la aplicación; prueba de reidentificación; prueba de fronteras entre módulos; gitleaks; empaquetado de fuente, migraciones y archivo de bloqueo; evento `merge_group`. El filtro `paths` cubre la carpeta de la API, las migraciones y el workflow. Se conserva `GIT_DEFAULT_HASH: sha256` |
| `ci-frontend.yml` | Node 24, `npm ci`, `npm run build` y artefacto | Evento `merge_group`; el build incluye el GeoJSON de las zonas y `public/_headers`; la prueba de las zonas corre en el CI |
| `cd-api.yml` | Descarga el artefacto, genera `appsettings.json`, copia por `rsync`, crea el entorno virtual, instala `requirements.txt` y ejecuta `transparencia-deploy`; solo manual | Staging automático tras el CI y production manual con aprobación; comprueba el archivo de bloqueo y las migraciones; instala las dependencias desde el archivo de bloqueo; hace el respaldo previo y aplica las migraciones. `rsync --delete` conserva el entorno virtual, las cachés y `appsettings.json` |
| `cd-api.yml`, verificación final | `curl` a `/api/health` en el puerto local, hasta 15 intentos | Se conserva `/api/health` y se agrega la comprobación de que la unidad del trabajador está activa y de que la regla de caché del corte público responde con `HIT` en staging |
| `cd-frontend.yml` | Manual, sin grupo de concurrencia | Staging automático tras el CI, production manual con aprobación y un grupo de concurrencia por entorno |
| `transparencia-deploy.sh` | Unidad de `uvicorn` para la API; un sitio de Nginx en `LISTEN_PORT` 8000 que enruta por `Origin` | Segunda unidad del trabajador; se conservan `NoNewPrivileges`, `PrivateTmp`, `ProtectSystem`, `ProtectHome` y `APPSETTINGS_PATH`; sitio de Nginx en 443, con proxy a `/api`, que enruta por nombre de host y no por `Origin` |
| `bootstrap-vps.sh` | Instala `python3`, `python3-venv`, `python3-pip` y Nginx | Exige Python 3.11 o superior; instala PostgreSQL con PostGIS y los directorios de cada entorno (entorno virtual y respaldos); restringe el firewall a los rangos de Cloudflare |
| `src/app/cors.py` | Agrega `Access-Control-Allow-Credentials: true` a todo origen permitido que no sea `*` | Las rutas públicas responden sin credenciales; las privadas responden CORS con credenciales solo a los orígenes permitidos |
| Lectura de configuración | La API relee el archivo si cambia su fecha de modificación | La API lo lee y valida al arrancar; un cambio de configuración se aplica con el reinicio que hace cada despliegue |

PyPI publica ruedas `manylinux` para aarch64 de psycopg-binary, rapidfuzz y pydantic-core (verificado el 12 de diciembre de 2026): si la VPS es arm64, no necesita compilador para ellas. La arquitectura de la VPS no consta en el repositorio. El resto de las dependencias se verifica en el primer issue de la API.

Los pasos de Nginx para el tiempo real (ADR [0010](../adr/0010-actualizacion-en-vivo.md)) cambian el proxy de `/api`: se retiran los encabezados `Upgrade` y `Connection "upgrade"` porque ya no hay WebSockets; el proxy usa HTTP/1.1 con `Connection` vacío y no almacena la respuesta (FastAPI envía `X-Accel-Buffering: no` en los flujos SSE); y `proxy_read_timeout` queda por encima de los 15 segundos del comentario de verificación que envía SSE. Que Cloudflare entregue el flujo sin almacenarlo, y que una conexión abierta de más de 60 segundos sobreviva en el Nginx real con el dominio servido por HTTP/2, se prueba en staging.

## Archivos estáticos del observatorio en Pages

- `frontend/public/_headers` fija `Cache-Control: public, max-age=31536000, immutable` para `/assets/*`. Vite copia `public/` a la raíz de `dist/` sin cambios, y Pages aplica `_headers` a los archivos estáticos, no a las respuestas de Pages Functions ([documentación](https://developers.cloudflare.com/pages/configuration/headers/)).
- El archivo declara un solo `Cache-Control` por ruta: un encabezado repetido se une con coma y Pages no avisa del conflicto.
- El GeoJSON de cada ciudad vive en `frontend/src/zonas/` y se importa con `?url`, de modo que Vite lo emite en `dist/assets/` con el hash del contenido en el nombre (ADR [0009](../adr/0009-mapas-y-graficas.md)). Cambiar el tamaño de celda exige regenerar el archivo, abrir un PR y desplegar Pages.
- Pages admite 25 MiB por archivo ([límites](https://developers.cloudflare.com/pages/platform/limits/)); el tamaño del GeoJSON se mide al exportarlo.

## Regla de caché del corte público

Cloudflare no guarda JSON por defecto: guarda según la extensión del archivo, y no guarda una respuesta que traiga `Set-Cookie` ([comportamiento por defecto](https://developers.cloudflare.com/cache/concepts/default-cache-behavior/)). Sin una regla explícita, cada visitante del observatorio llegaría a la VPS en cada intervalo (ADR [0010](../adr/0010-actualizacion-en-vivo.md)). La regla se crea en el panel de Cloudflare de la zona del dominio de la API:

| Campo | Valor |
|---|---|
| Expresión | Nombre de host de la API y ruta que empieza por el prefijo público del corte (lo fija el primer issue del observatorio) |
| Elegibilidad | Elegible para caché |
| Edge TTL | Usar el encabezado `Cache-Control` si existe y no guardar si no existe |
| Browser TTL | Respetar el origen |

La ruta responde `Cache-Control: public` con `max-age` igual al intervalo en segundos, sin `Set-Cookie` ([ajustes de Cache Rules](https://developers.cloudflare.com/cache/how-to/cache-rules/settings/)). La regla no puede alcanzar rutas privadas: se limita al prefijo público y las rutas privadas responden `Cache-Control: no-store`. Comprobaciones en staging, después de crearla:

1. La segunda lectura del corte devuelve `CF-Cache-Status: HIT` ([estados de caché](https://developers.cloudflare.com/cache/concepts/cache-responses/)) y la respuesta no trae `Set-Cookie`.
2. Ninguna ruta privada devuelve `HIT`.
3. El origen de staging y el de production reciben cada uno su `Access-Control-Allow-Origin`; Cloudflare incluye el encabezado `Origin` en lo que identifica una copia guardada ([CORS](https://developers.cloudflare.com/cache/cache-security/cors)).
4. La edad de una cifra, calculada con el encabezado `Age` y la fecha del corte, no pasa de dos intervalos.

La regla vive fuera del repositorio. Si falta o se escribe mal, la VPS atiende cada lectura y nada falla a la vista, por eso la comprobación 1 se repite en cada despliegue de staging.

## TLS de origen y firewall

| Hoy | Riesgo | Estado objetivo |
|---|---|---|
| Nginx escucha en el puerto 8000 sin TLS | Si el modo de Cloudflare es Flexible, el tramo entre Cloudflare y la VPS va sin cifrar: Cloudflare documenta que en ese modo conecta al origen por HTTP | Certificado de origen de Cloudflare en Nginx, puerto 443 y modo Full (strict) |
| El puerto 8000 no está entre los puertos que Cloudflare reenvía por defecto | Para llegar a él hace falta una Origin Rule que cambie el puerto de destino, o un registro sin proxy | Con el 443 no hace falta ninguna regla de puerto |
| El README indica que el puerto 8000 se abre en el firewall de Hetzner Cloud; no consta desde qué orígenes | Si está abierto a todo Internet, cualquiera que conozca la IP llega al origen sin pasar por Cloudflare | Firewall abierto solo a los rangos de IP de Cloudflare |

El estado objetivo, paso por paso:

1. Quien administra la VPS genera en el panel de Cloudflare un certificado de origen (Origin CA) que cubre los nombres de host de production y staging. El certificado admite hasta 200 nombres y comodines de un solo nivel. La llave privada se muestra una sola vez; se instala en la VPS con permisos 600 para root y no pasa por el repositorio ni por el CD.
2. Nginx escucha en el 443 con ese certificado. El valor por defecto de `NGINX_LISTEN_PORT` pasa de 8000 a 443 en `cd-api.yml` y en `transparencia-deploy.sh`, y el puerto 8000 queda cerrado.
3. El modo de cifrado de Cloudflare se fija en Full (strict). Ese modo exige que el origen acepte HTTPS en el 443 y presente un certificado vigente, emitido por una autoridad pública o por Origin CA, cuyo nombre coincida con el host; de lo contrario los visitantes ven un error 526.
4. El firewall acepta el 443 solo desde los rangos de Cloudflare, que se publican en https://www.cloudflare.com/ips-v4 y https://www.cloudflare.com/ips-v6 (15 rangos IPv4 y 7 IPv6 el 12 de diciembre de 2026). Cloudflare anuncia los rangos nuevos antes de ponerlos en producción; la lista del firewall se revisa con esa publicación. El puerto 5432 de PostgreSQL y el 80 quedan cerrados. La regla de `bootstrap-vps.sh` que abre 80 y 443 cuando ufw está activo se restringe igual.
5. Como el certificado de origen solo lo reconoce Cloudflare, los nombres de host van con proxy activo; un navegador que llegue directo al origen vería un error de certificado, y el firewall no lo deja llegar.
6. Staging y production dejan de compartir host: cada uno tiene su nombre de host dentro de la zona de Cloudflare, con proxy activo y cubierto por el certificado, y Nginx enruta por `server_name`. Hoy los dos comparten `api.arkoiot.com` y `hackathon.arkoiot.com` y se separan por el encabezado `Origin`, que un cliente sin navegador no envía y por eso cae en production.

Cloudflare advierte que permitir sus IP no prueba que una petición haya pasado por la zona propia. Authenticated Origin Pulls cierra ese hueco con TLS mutuo entre Cloudflare y el origen, funciona sobre los modos Full y Full (strict) y exige que Nginx pida y verifique el certificado de cliente. No forma parte de esta decisión. Cloudflare no envía avisos de vencimiento de los certificados de origen: la fecha de vencimiento se anota en el calendario de operación.

## Secrets y configuración

El ADR [0003](../adr/0003-configuracion-y-secretos.md) se aplica en `cd-api.yml` así:

- `src/appsettings.example.json` lista todas las claves de la API con valores de ejemplo inofensivos. Hoy trae `environment`, `appName`, `greeting`, `features`, `cors` y `database.url`. La API valida al arrancar que estén las obligatorias y registra solo los nombres de las que faltan.
- Toda llave, contraseña o token es un secret del GitHub Environment, nunca una variable. Las variables siguen para lo que no es secreto: host de la VPS, usuario, nombres de host, orígenes CORS, intervalos y banderas.
- Ninguna llave viaja por `APPSETTINGS_OVERRIDES` ni por otra variable. Hoy, si una clave existe como variable y como secret, gana la variable, y `APPSETTINGS_OVERRIDES` admite cualquier clave; con el cambio, el paso que genera el archivo falla si una clave secreta llega por variable.
- GitHub no permite enumerar los secrets, así que cada uno se mapea de forma explícita en el paso que genera el archivo, como hoy `DATABASE_URL`, y entra a `jq` con `--arg`.
- GitHub redacta los secrets que se imprimen en los registros, pero su documentación aclara que esa redacción no está garantizada. Por eso el CD nunca imprime valores y el paso final sigue listando solo los nombres de las claves.
- `VPS_KNOWN_HOSTS` pasa a ser obligatorio: hoy, si falta, el CD usa `ssh-keyscan` y emite una advertencia; con el cambio, el CD falla.
- En production se activan los revisores requeridos del Environment: con esa regla un job no accede a los secrets hasta que alguien aprueba.
- gitleaks corre en el CI de cada PR.

Secrets que la arquitectura necesita, por propósito. El nombre de cada uno se fija en el issue que lo usa.

| Propósito | Entra a `appsettings.json` |
|---|---|
| URL de conexión del rol de la aplicación (existe hoy como `DATABASE_URL`) | Sí |
| Credencial del rol administrador de migraciones | No: viaja por la entrada estándar de la sesión SSH que ejecuta las migraciones y no queda en disco ni en los argumentos de un proceso |
| Llave HMAC de los seudónimos del documento, versionada | Sí |
| Llave HMAC del índice ciego del teléfono, versionada | Sí |
| Llave maestra del cifrado por campo, versionada | Sí |
| Llave de firma de sesiones y de tokens CSRF | Sí |
| Secreto de la aplicación, token de acceso y token de verificación del webhook de WhatsApp Cloud API | Sí, cuando el número esté aprobado |
| Llave del recurso de voz a texto (Azure AI Speech, East US 2) | Sí; sin ella la transcripción queda apagada |
| Llave de la API de Anthropic, de un espacio de trabajo con inferencia solo en Estados Unidos | Sí; sin ella la extracción queda apagada |

Las llaves versionadas conservan las versiones anteriores que hagan falta para leer los datos ya guardados. Rotar una llave exige volver a desplegar, porque el archivo se regenera en cada despliegue.

## PostgreSQL

Instalado en la VPS el 13 de diciembre de 2026 (UTC), antes de cargar cualquier dato:

| Dato | Valor |
|---|---|
| PostgreSQL | 18.7 (`18.7-1.pgdg26.04+5`), clúster `18/main` en `127.0.0.1:5432` |
| PostGIS | 3.7.0 |
| Memoria medida antes de instalar | 3.796 MB totales, 3.155 MB disponibles |
| Disco libre medido antes de instalar | 34 GB |
| Bases | `traza_staging` y `traza_production` |
| Registros | `log_statement=none`, `log_parameter_max_length=0`, `log_parameter_max_length_on_error=0` |
| Migraciones aplicadas | 7 por base: 3 del núcleo y 4 de módulos (`identidad`, `registro`, `ingesta`, `entregas`) |

Los cinco roles se crean con `deploy/postgres/roles.sql`, no con las migraciones: `traza_admin` (administrador de migraciones, dueño de los objetos), `traza_conexion` (login de la aplicación), `traza_aplicacion` y `traza_publico` (sin login) y `traza_funciones` (dueño de funciones `SECURITY DEFINER`). Ninguno es superusuario y solo los dos primeros tienen login. `traza_admin` tiene `BYPASSRLS` para que `pg_dump` pueda respaldar tablas con RLS forzado; la aplicación nunca usa ese rol. `deploy/postgres/provision.sh` crea las bases, extensiones, permisos y contraseñas; `deploy/postgres/instalar.sh` instala y configura el clúster.

Como PostgreSQL separa roles por clúster y no por base, ambos entornos comparten los mismos nombres de rol y la misma contraseña de rol; la separación efectiva es por base y por URL de conexión. La separación estricta de credenciales por entorno queda pendiente.

El respaldo previo a cada migración lo hace `deploy/postgres/migrar-remoto.sh` (`pg_dump -Fc` + `pg_restore --list`). El respaldo diario cifrado fuera de la VPS y la restauración de prueba siguen siendo pasos manuales; no se han ejecutado todavía. La carga de datos no forma parte de este issue: se hará desde CSV en otro issue.


## Migraciones

- Los archivos SQL están numerados por módulo, en la carpeta de cada módulo, y solo avanzan. Un orden de módulos declarado fija qué se aplica antes: identidad y acceso y auditoría primero.
- Un aplicador, que se ejecuta en la VPS dentro del CD, aplica en orden los archivos que aún no se han aplicado, cada uno en su transacción. Registra módulo, número y suma de verificación en una tabla de control, rechaza un archivo ya aplicado cuyo contenido cambió y se detiene ante el primer error.
- Se aplican con el rol administrador, distinto del de la aplicación, después del respaldo previo y antes de reiniciar las unidades.
- Cada migración funciona con el código que estaba en producción antes del despliegue: primero se agrega, después se usa y lo que deja de usarse se anula, no se elimina. Así volver a un `run_id` anterior del CI no deja la base inutilizable.
- El CI aplica todas las migraciones sobre una base vacía y corre las pruebas de políticas. Una prueba rechaza migraciones con DELETE, TRUNCATE o DROP sobre tablas o columnas con datos.
- Revertir una migración se hace con otra migración hacia adelante.

## Respaldos y reversión

- Antes de cada migración, `pg_dump` en formato personalizado (`-Fc`) de la base del entorno, con la fecha en el nombre. El CD comprueba que el archivo se pueda listar con `pg_restore --list` y no migra si falla.
- Cada día, un `pg_dump` de cada base, cifrado con una llave pública cuya llave privada no está en la VPS, y copiado a un almacenamiento fuera de la VPS.
- Una restauración de prueba en una base aparte antes de cargar datos reales, y después de forma periódica. La restauración parte del script de aprovisionamiento de roles, porque `pg_dump` de una base no incluye los roles, y termina con las pruebas de políticas.
- Límite del respaldo: la documentación de PostgreSQL señala que `pg_dump` no suele ser la herramienta de respaldo regular de una base en producción. Con un respaldo diario, la pérdida posible llega a las últimas 24 horas. Si un piloto exige menos, se agrega archivado continuo, que no forma parte de esta decisión.
- La reversión de código es volver a desplegar un `run_id` anterior del CI; ambos CD ya lo permiten. Los artefactos se conservan 7 días, así que una reversión más antigua exige volver a correr el CI sobre ese commit.
- La reversión de una migración se hace con otra migración hacia adelante, nunca borrando.

## Orden de un despliegue

Staging:

1. Un PR entra a `main` por la cola de merge, sin aprobación humana.
2. El CI correspondiente pasa completo sobre `main` y publica el artefacto.
3. El CD de staging se dispara al terminar el CI y despliega ese artefacto.

Production: quien despliega ejecuta `cd-api.yml` o `cd-frontend.yml` con el entorno `production` y, si hace falta, el `run_id`, y espera la aprobación del Environment.

Desde ahí, para la API, el orden es el mismo en los dos entornos:

1. El CD descarga el artefacto y genera `appsettings.json` con las variables y los secrets del entorno.
2. Sube fuente y configuración al directorio del entorno, `/opt/transparencia-api-staging/` o `/opt/transparencia-api-production/`.
3. Hace el respaldo previo y verifica que se pueda listar.
4. Aplica con el rol administrador las migraciones que aún no se han aplicado.
5. Crea o actualiza el entorno virtual e instala las dependencias.
6. Ejecuta `transparencia-deploy`, que escribe las unidades de la API y del trabajador y el sitio de Nginx, valida `nginx -t`, reinicia las unidades y recarga Nginx.
7. Verifica `/api/health`, que la unidad del trabajador esté activa y, en staging, que el corte público salga de la caché.
8. Escribe el resumen del despliegue.

## Datos de infraestructura sin verificar

Contrastado con `.github/workflows`, `deploy/vps` y el README del repositorio el 12 de diciembre de 2026.

| Dato | Qué dice el repositorio | Estado |
|---|---|---|
| Host de la API de staging | `cd-api.yml` usa `api.arkoiot.com,hackathon.arkoiot.com` como `server_name` de los dos entornos y Nginx separa staging por el `Origin` de la interfaz. El README indica que `staging.transparencia-1ih.pages.dev` lo sirve Cloudflare Pages y que sus peticiones no llegan a la VPS | Sin dato de un nombre de host propio de staging para la API. El estado objetivo lo necesita dentro de la zona de Cloudflare, con proxy activo y cubierto por el certificado de origen |
| Modo TLS de Cloudflare para el dominio de la API | El README solo afirma que Cloudflare termina el TLS | Sin dato. Mientras el modo sea Flexible, el tramo hacia la VPS va sin cifrar; se cambia a Full (strict) cuando Nginx ya sirva el 443 |
| Firewall del puerto 8000 | El README indica que el 8000 se abre en el firewall de Hetzner Cloud y que ufw está inactivo; `bootstrap-vps.sh` solo abre 80 y 443, y solo si ufw está activo | Sin dato de si el 8000 está restringido a los rangos de Cloudflare. Se confirman las reglas que existen hoy y se reemplazan por las del estado objetivo |
| Capacidad, sistema operativo y arquitectura de la VPS | El repositorio no dice cuánta memoria y disco tiene, qué sistema operativo ni qué arquitectura, ni qué versión de `python3` trae | Sin dato. El CI prueba con Python 3.13 y se necesita 3.11 o superior en la VPS |
| País y región de la VPS | El repositorio no los dice | Sin dato; el aviso de privacidad los incluye |
| Reglas de la rama `main` | No están en los archivos del repositorio: se configuran en GitHub | La decisión del equipo es PR obligatorio, sin aprobación humana y con cola de merge; no se verificó en la configuración del repositorio |

## Fuentes consultadas

Todas el 12 de diciembre de 2026.

- Cloudflare, modo Full (strict): https://developers.cloudflare.com/ssl/origin-configuration/ssl-modes/full-strict/
- Cloudflare, modo Flexible: https://developers.cloudflare.com/ssl/origin-configuration/ssl-modes/flexible/
- Cloudflare, certificados de origen: https://developers.cloudflare.com/ssl/origin-configuration/origin-ca/
- Cloudflare, puertos de red: https://developers.cloudflare.com/fundamentals/reference/network-ports/
- Cloudflare, Origin Rules: https://developers.cloudflare.com/rules/origin-rules/features/
- Cloudflare, direcciones IP: https://developers.cloudflare.com/fundamentals/concepts/cloudflare-ip-addresses/ y https://www.cloudflare.com/ips-v4, https://www.cloudflare.com/ips-v6
- Cloudflare, Authenticated Origin Pulls: https://developers.cloudflare.com/ssl/origin-configuration/authenticated-origin-pull/
- Cloudflare, comportamiento de caché por defecto: https://developers.cloudflare.com/cache/concepts/default-cache-behavior/
- Cloudflare, ajustes de Cache Rules: https://developers.cloudflare.com/cache/how-to/cache-rules/settings/
- Cloudflare, estados de caché: https://developers.cloudflare.com/cache/concepts/cache-responses/
- Cloudflare, CORS y caché: https://developers.cloudflare.com/cache/cache-security/cors
- Cloudflare Pages, encabezados `_headers`: https://developers.cloudflare.com/pages/configuration/headers/
- Cloudflare Pages, límites: https://developers.cloudflare.com/pages/platform/limits/
- GitHub, cola de merge: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue
- GitHub, secrets: https://docs.github.com/en/actions/concepts/security/secrets
- PostgreSQL, versiones soportadas: https://www.postgresql.org/support/versioning/
- PostgreSQL, `pg_dump`: https://www.postgresql.org/docs/current/app-pgdump.html
- PyPI, ruedas y requisitos de Python: https://pypi.org/pypi/psycopg-binary/json, https://pypi.org/pypi/rapidfuzz/json, https://pypi.org/pypi/pydantic-core/json, https://pypi.org/pypi/fastapi/json
- FastAPI, Server-Sent Events: https://fastapi.tiangolo.com/tutorial/server-sent-events/
