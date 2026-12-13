# Despliegue

Estado real del despliegue en `main` (diciembre de 2026), estado objetivo de TRAZA y cambios que este exige a los pipelines del repositorio. Las decisiones están en los ADR [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0002](../adr/0002-postgresql-con-permisos-en-la-base.md), [0003](../adr/0003-configuracion-y-secretos.md), [0010](../adr/0010-actualizacion-en-vivo.md) y [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md), aceptados el 12 de diciembre de 2026; el [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) agrega la llave del modelo de lenguaje.

## Estado objetivo

| Pieza | Dónde | Cómo se despliega |
|---|---|---|
| Interfaz: observatorio público y áreas con sesión | Cloudflare Pages, rama `main` para production y rama `staging` para staging | `ci-frontend.yml` y `cd-frontend.yml`; el GeoJSON de las zonas y `public/_headers` viajan en el build. Interfaz y API se publican por separado: la API acepta como origen la interfaz de su entorno |
| API | VPS: unidad de systemd por entorno, en `127.0.0.1` (puerto 3001 en production, 5001 en staging) | `ci-api.yml` (pruebas de API, lint, tipos, auditoría y gitleaks) y `ci-db.yml` (PostGIS, migraciones y pruebas de base) |
| Proceso trabajador | VPS: segunda unidad de systemd por entorno, con el mismo código | Pendiente en #49; el wrapper actual solo instala la API |
| PostgreSQL con PostGIS | VPS: un clúster con una base por entorno, sin puerto público | Aprovisionamiento una sola vez; migraciones y semilla ficticia en el CD; staging y production usan el backend `postgres` |
| Nginx | VPS: puerto 443 con certificado de origen de Cloudflare; enruta por el `Origin` de la UI | `transparencia-deploy` |
| Regla de caché del corte público | Cloudflare, sobre la ruta pública de la API | Panel de Cloudflare; se describe más abajo |
| Respaldos | VPS y fuera de la VPS | `migrar-remoto.sh` cifra y publica el respaldo en cada migración; la tarea diaria está pendiente |

Staging y production comparten la VPS y se separan por base de datos, directorio, unidades de systemd, secrets del GitHub Environment, nombre de host y puerto local.

El camino de una petición privada: el navegador llega a Cloudflare, que lo atiende en modo Full (strict) y lo reenvía por HTTPS al puerto 443 de la VPS. Nginx reenvía `/api` y las rutas del formulario de registro sin JavaScript a la API. Un sitio por defecto cierra la conexión ante cualquier otro nombre de host, de modo que una petición directa a la IP no llega a ninguna aplicación.

La interfaz de Pages consulta la API desde otro origen. La API responde CORS solo a los orígenes de Pages que figuran en `cors.allowedOrigins` (`CORS_ALLOWED_ORIGINS` de cada Environment), con el origen exacto: con `*` no hay credenciales. Las rutas públicas de agregados se piden sin credenciales; las privadas se piden con `credentials: "include"` y la API les responde `Access-Control-Allow-Credentials: true`, que hoy `src/app/cors.py` agrega a todo origen permitido que no sea `*` ([ADR 0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md)). La interfaz toma la dirección de la API de la variable de build `VITE_API_BASE_URL`, que en cada entorno apunta a la API de ese entorno.

## Ramas, entornos y aprobaciones

- `main` exige un PR, no pide aprobación humana y usa cola de merge.
- Staging se despliega solo en cada merge a `main`. Production se despliega a mano y espera la aprobación del Environment.

Los workflows actuales ya aplican el flujo:

| Tema | Estado |
|---|---|
| Staging de la API | `cd-api.yml` se dispara con `workflow_run` cuando `ci-api.yml` termina bien sobre `main` y despliega el artefacto de esa ejecución |
| Staging del frontend | `cd-frontend.yml` sigue siendo manual; Cloudflare Pages publica por rama |
| Production | Manual (`workflow_dispatch`) y el Environment `production` tiene revisores requeridos: el job no accede a los secrets hasta que alguien aprueba |
| Cola de merge | `ci-api.yml`, `ci-frontend.yml` y `ci-db.yml` escuchan `merge_group`; sin ese evento el check requerido no se reporta |
| Concurrencia | El CI y el CD de staging usan un grupo por workflow y rama: un cambio nuevo a `main` cancela el run anterior. En `merge_group`, production y `cd-db` no se cancela nada |

## Lo que existe hoy

Leído del repositorio en `main` (diciembre de 2026).

| Pieza | Pipeline | Destino | Entornos |
|---|---|---|---|
| Interfaz (Vite) | `ci-frontend.yml` instala con `npm ci` (Node 24), compila y publica el artefacto `frontend-build`; `cd-frontend.yml` despliega a mano con Wrangler | Cloudflare Pages | staging y production por rama de Pages (`staging` y `main`) |
| API FastAPI | `ci-api.yml` instala `src/requirements.txt` con Python 3.14, corre el subconjunto crítico de pruebas, importa `app.main` y empaqueta `src/` como artefacto `api-source`; `cd-api.yml` despliega por SSH | VPS con systemd y Nginx | production en el puerto local 3001, staging en el 5001 |

Otros hechos del repositorio que el cambio toca:

- `src/requirements.txt` fija `fastapi==0.168.0` y `uvicorn==0.56.0`, sin archivo de bloqueo.
- `cd-api.yml` descarga el artefacto, genera `appsettings.json` con `datos.backend` en `postgres` (y `seguridad.sesion_simulada` en `false` para production), copia `src/` con `rsync --delete` a `/opt/transparencia-api-staging/src` o `/opt/transparencia-api-production/src` (excluye `venv`, `.venv` y cachés), crea o actualiza con `python3 -m venv` un entorno virtual por entorno, instala `requirements.txt`, ejecuta `transparencia-deploy` con `sudo` y consulta `/api/health` en `127.0.0.1` hasta 15 veces.
- `transparencia-deploy.sh` escribe la unidad de systemd con `uvicorn app.main:app --host 127.0.0.1` y el puerto local del entorno (3001 en production, 5001 en staging), con `NoNewPrivileges`, `PrivateTmp`, `ProtectSystem=full`, `ProtectHome` y `APPSETTINGS_PATH`.
- Nginx escucha en el puerto **443** con el certificado de origen y un solo site con `map $http_origin`: staging (`https://staging.transparencia-1ih.pages.dev`) va al 5001 y el resto al 3001. El sitio por defecto responde 444. El CD exige la versión 2 del wrapper, que valida el certificado, la llave y los nombres, y ejecuta `nginx -t` antes de reiniciar la API.
- `bootstrap-vps.sh` instala `python3`, `python3-venv`, `python3-pip`, Nginx y ufw, crea `/etc/nginx/tls`, instala el wrapper y el script de firewall, y aplica las reglas de Cloudflare.
- `DATABASE_URL` y las cuatro llaves (`TRAZA_SEUDONIMO_LLAVE_V1`, `TRAZA_CIFRADO_LLAVE_V1`, `TRAZA_INDICE_CIEGO_LLAVE_V1`, `TRAZA_SESION_LLAVE_V1`) salen de secrets; el resto de la configuración sale de variables no secretas. El CD falla si una clave secreta llega como variable o por `APPSETTINGS_OVERRIDES`. El archivo queda con permisos 600 y el paso que lo genera imprime solo los nombres de sus claves.
- `src/app/config.py` relee `appsettings.json` en cada petición si cambia su fecha de modificación.
- Ambos CI conservan los artefactos 7 días (`retention-days: 7`) y definen `GIT_DEFAULT_HASH: sha256`.

## Cambios que TRAZA exige a los pipelines

| Archivo | Estado actual |
|---|---|
| `ci-api.yml` | Python 3.14; subconjunto crítico que no toca PostgreSQL (`-m "ci_api and not postgres"`) en paralelo con `pytest-xdist`; `ruff`, `mypy`, `pip-audit` y `gitleaks`; artefacto `api-source`; check final `API CI OK`; eventos `push` a `main`, `merge_group` y `workflow_dispatch`, sin `pull_request` |
| `ci-db.yml` | PostgreSQL con PostGIS; crea un dueño de migraciones NOSUPERUSER (`traza_admin_ci`) y aplica las migraciones como ese dueño; subconjunto crítico de PostgreSQL (`-m "ci_db and postgres"`) en un solo proceso; `merge_group` |
| `cd-api.yml` | Staging automático al terminar bien `ci-api.yml` sobre `main`; production manual con aprobación; artefacto del `run_id` indicado o del último CI exitoso de `main`; genera `appsettings.json` con backend `postgres` |
| `cd-db.yml` | Manual; toma el artefacto de una ejecución exitosa de `ci-api.yml` en `main`; sube las migraciones a `migraciones/latest` sin tocar el código en ejecución; respaldo con `pg_dump`, verificación con `pg_restore --list`, restauración real, cifrado con `age` y copia fuera de la VPS; carga la semilla ficticia de forma idempotente |
| `ci-frontend.yml` | Node 24, `npm ci`, `npm run build`, artefacto y `merge_group` |
| `cd-frontend.yml` | Manual, con grupo de concurrencia por entorno |
| `transparencia-deploy.sh` | Unidad de la API, unidad independiente del trabajador (`transparencia-worker-<entorno>` si existe `app/trabajador.py`), sitio Nginx por `server_name` con `limit_conn` y SSE sin buffering (#49, #43) |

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

Estado en el repositorio (issue #11), con la parte de Cloudflare y la VPS pendiente de aplicar en el panel y en la máquina:

- `transparencia-deploy.sh` escribe un solo site TLS en `/etc/nginx/sites-available/transparencia-api-tls.conf`, escucha en **443** con el certificado de origen (`/etc/nginx/tls/origin.crt` y `.key`, 600 de root) y enruta por el `Origin` de la UI al puerto local 3001/5001.
- Antes de reiniciar nada, el wrapper comprueba que el certificado no esté vencido, que la llave corresponda, que cubra cada nombre de host (SAN o CN) y que `nginx -t` acepte la configuración. Si algo falla, no reinicia la API ni recarga Nginx.
- Un sitio por defecto responde 444 a cualquier otro nombre de host. El puerto 8000 y el `map $http_origin` anterior dejan de existir; el CD exige la versión 2 del wrapper y falla si la VPS todavía tiene el viejo.
- `deploy/vps/actualizar-firewall-cloudflare.sh` descarga los rangos publicados por Cloudflare, valida que sean CIDR y reemplaza las reglas del 443. Cierra 80, 8000 y 5432 y conserva SSH. Si la descarga o la validación fallan, no toca el firewall. El firewall de Hetzner Cloud se ajusta en su panel con la misma lista.
- `bootstrap-vps.sh` instala `ufw`, crea `/etc/nginx/tls`, instala el wrapper y el script de firewall, y aplica las reglas de Cloudflare.

Pasos manuales que no puede hacer el repositorio:

1. Generar en Cloudflare el certificado de origen que cubra `api.arkoiot.com` y `hackathon.arkoiot.com`, instalarlo con permisos 600 de root y anotar su vencimiento en el calendario.
2. Poner `api.arkoiot.com` y `hackathon.arkoiot.com` en la zona de Cloudflare con proxy activo y modo **Full (strict)**. Un registro sin proxy no confía en el certificado de origen y queda fuera del firewall.
3. Aplicar el firewall en la VPS y en el panel de Hetzner. Comprobar desde fuera que 80, 8000 y 5432 no responden y que el 443 rechaza IPs que no sean de Cloudflare.
4. Cuando production y staging ya sirvan TLS, retirar el sitio histórico de 8000 con `sudo /usr/local/sbin/transparencia-deploy --retirar-legado`. El wrapper lo conserva durante la transición para no cortar el otro entorno.

> **Salvedad:** un certificado autofirmado solo sirve para validar el pipeline. **No actives Full (strict)** ni retires el sitio de 8000 hasta instalar el Origin CA Certificate real de Cloudflare; Full (strict) rechaza un certificado autofirmado.

Cloudflare advierte que permitir sus IP no prueba que una petición haya pasado por la zona propia. Authenticated Origin Pulls cierra ese hueco con TLS mutuo entre Cloudflare y el origen; no forma parte de esta decisión. Cloudflare no envía avisos de vencimiento de los certificados de origen.

## Secrets y configuración

El ADR [0003](../adr/0003-configuracion-y-secretos.md) se aplica en `cd-api.yml` así:

- `src/appsettings.example.json` lista todas las claves de la API con valores de ejemplo inofensivos: `environment`, `appName`, `greeting`, `features`, `cors`, `red`, `datos`, `database`, `seguridad` (seudónimo, cifrado, índice ciego, sesión y parámetros de acceso). La API valida al arrancar que estén las obligatorias y registra solo los nombres de las que faltan.
- Toda llave, contraseña o token es un secret del GitHub Environment, nunca una variable. Las variables siguen para lo que no es secreto: host de la VPS, usuario, nombres de host, orígenes CORS, intervalos y banderas.
- Staging es la excepción para tres llaves: seudónimo, cifrado e índice ciego se toman de `src/appsettings.example.json` y no de los secrets. Staging solo guarda datos ficticios, y la semilla que `cd-db.yml` carga allí se cifra con esas llaves de ejemplo (`scripts/generar_datos_simulados.py`); con otras llaves, el QR del comerciante, el contacto y las búsquedas por documento o teléfono fallan al descifrar. El CD comprueba que las tres sean de ejemplo antes de usarlas. La llave de sesión sigue saliendo de su secret, y production exige las cuatro: la API rechaza allí cualquier llave de ejemplo (`src/app/nucleo/configuracion.py`).
- El CD falla si una clave secreta llega como variable o por `APPSETTINGS_OVERRIDES`, con un mensaje que nombra la ruta y nunca el valor. El mapeo explícito de secrets incluye `DATABASE_URL`, `TRAZA_SEUDONIMO_LLAVE_V1`, `TRAZA_CIFRADO_LLAVE_V1`, `TRAZA_INDICE_CIEGO_LLAVE_V1` y `TRAZA_SESION_LLAVE_V1`.
- GitHub no permite enumerar los secrets, así que cada uno se mapea de forma explícita en el paso que genera el archivo y entra a `jq` con `--arg`.
- GitHub redacta los secrets que se imprimen en los registros, pero su documentación aclara que esa redacción no está garantizada. Por eso el CD nunca imprime valores y el paso final sigue listando solo los nombres de las claves.
- `VPS_KNOWN_HOSTS` es obligatorio: si falta, el CD falla antes de conectar y no usa `ssh-keyscan`.
- En production se activan los revisores requeridos del Environment: con esa regla un job no accede a los secrets hasta que alguien aprueba.
- gitleaks corre en el CI de cada PR.

Secrets que la arquitectura necesita, por propósito. El nombre de cada uno se fija en el issue que lo usa.

| Propósito | Entra a `appsettings.json` |
|---|---|
| URL de conexión del rol de la aplicación (`DATABASE_URL`, por entorno) | Sí |
| Llave HMAC del seudónimo del documento (`TRAZA_SEUDONIMO_LLAVE_V1`) | Sí |
| Llave maestra del cifrado por campo (`TRAZA_CIFRADO_LLAVE_V1`) | Sí |
| Llave HMAC del índice ciego del teléfono (`TRAZA_INDICE_CIEGO_LLAVE_V1`) | Sí |
| Llave de firma de sesiones y CSRF (`TRAZA_SESION_LLAVE_V1`) | Sí |
| Credencial del rol administrador de migraciones (`TRAZA_ADMIN_DATABASE_URL`, por entorno) | No: viaja por la entrada estándar de la sesión SSH que ejecuta las migraciones y no queda en disco ni en los argumentos de un proceso |
| Credencial del rol de respaldo (`TRAZA_RESPALDO_DATABASE_URL`, por entorno) | No: solo la usa `pg_dump` en la VPS |
| Llave pública de `age` para cifrar respaldos (`TRAZA_RESPALDO_PUBLICA`) | No |
| Llave privada de `age` para una restauración manual (`TRAZA_RESPALDO_PRIVADA`) | No; no está en la VPS |
| Destino opcional de `rclone` para la copia fuera de la VPS (`TRAZA_RESPALDO_DESTINO`) | No |
| Huellas SSH de la VPS (`VPS_KNOWN_HOSTS`, por entorno) | No; el CD falla si falta |
| Secreto de la aplicación, token de acceso y token de verificación del webhook de WhatsApp Cloud API | Sí, cuando el número esté aprobado y el issue que usa la llave fije su nombre |
| Llave del recurso de voz a texto (Azure AI Speech, East US 2) (`AZURE_SPEECH_KEY`) y su región (`AZURE_SPEECH_REGION`) | Sí; sin la llave la capacidad queda apagada |
| Llave de la API de Anthropic, de un espacio de trabajo con inferencia solo en Estados Unidos (`ANTHROPIC_API_KEY`) y el modelo (`ANTHROPIC_MODEL`) | Sí; sin la llave la capacidad queda apagada |
| Token del bot de Telegram (`TELEGRAM_BOT_TOKEN`) y secreto del webhook (`TELEGRAM_WEBHOOK_SECRET`) | Sí; sin el token el canal queda apagado |
| Llave de Kapso (`KAPSO_API_KEY`), número (`KAPSO_PHONE_NUMBER_ID`) y secreto del webhook (`KAPSO_WEBHOOK_SECRET`) | Sí; sin los tres el canal WhatsApp por Kapso queda apagado |

### Webhook de Telegram

Los canales se habilitan **solo en production**. La variable `CANAL_MENSAJERIA` del Environment acepta uno o varios canales separados por coma: por ejemplo `telegram,whatsapp` en production y `ninguno` en staging. Así ningún bot recibe actualizaciones en staging aunque tenga credenciales.

El workflow manual `telegram-webhook.yml` registra, consulta o elimina el webhook del bot contra la API pública:

```text
https://api.arkoiot.com/api/conversacion/telegram/webhook
```

La URL sale de la variable `WEBHOOK_TELEGRAM_URL` (o del campo `url` al ejecutar el workflow). El secreto viaja como `secret_token` de `setWebhook` y la API lo valida en tiempo constante con `X-Telegram-Bot-Api-Secret-Token`. El token del bot nunca se imprime.

Telegram admite **un solo webhook por bot**, por eso el workflow usa siempre el Environment `production`. En local se usa long polling (`TELEGRAM_POLLING=true`) y no se registra webhook.

Las llaves versionadas conservan las versiones anteriores que hagan falta para leer los datos ya guardados. Rotar una llave exige volver a desplegar, porque el archivo se regenera en cada despliegue.

### WhatsApp por Kapso

Con `CANAL_MENSAJERIA=whatsapp` el canal externo es WhatsApp a través de Kapso ([ADR 0023](../adr/0023-whatsapp-por-kapso.md)). Con `telegram,whatsapp` los dos canales reciben actualizaciones al mismo tiempo. `kapso` sigue aceptándose como alias técnico. El webhook de Kapso se registra una vez por número:

```text
python -m app.modulos.conversacion.kapso_webhook --url https://api.arkoiot.com
```

y apunta a `https://api.arkoiot.com/api/conversacion/kapso/webhook`. `--numero` y `--info` solo leen y sirven para probar la llave sin enviar mensajes.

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
| Migraciones aplicadas | 22 en staging (9 del núcleo y 13 de módulos: `identidad`, `registro`, `ingesta` y `entregas`) al 13 de diciembre de 2026 |

Los roles compartidos se crean con `deploy/postgres/roles.sql` y no con las migraciones: `traza_aplicacion` y `traza_publico` (sin login, agrupan privilegios) y `traza_funciones` (sin login, dueño de las funciones `SECURITY DEFINER`). Cada entorno tiene sus propios roles con login: `traza_admin_<entorno>` (migraciones), `traza_conexion_<entorno>` (aplicación) y `traza_respaldo_<entorno>` (respaldo). Ninguno es superusuario. El administrador es NOCREATEROLE y NOBYPASSRLS; el respaldo es el único con `BYPASSRLS`, porque `pg_dump` debe leer todas las filas aunque RLS esté forzado. `traza_admin` y `traza_conexion` quedan como roles históricos sin login cuando termina la transición. `deploy/postgres/provision.sh` crea las bases, extensiones, permisos y contraseñas; `deploy/postgres/instalar.sh` instala el clúster y el verificador de restauraciones.

La separación de credenciales es por entorno: cada base solo acepta la conexión de sus roles, y las contraseñas son distintas. PostgreSQL comparte nombres de rol en el clúster, por eso los roles con login llevan el sufijo del entorno.

El respaldo previo a cada migración lo hace `deploy/postgres/migrar-remoto.sh`: `pg_dump -Fc` con el rol de respaldo, verificación con `pg_restore --list`, restauración real en una base temporal, cifrado con `age` y copia fuera de la VPS (artefacto del CD y, si se configura, `rclone`). La tarea diaria programada sigue pendiente; el CD ya deja un respaldo cifrado por cada migración.

Después de migrar, `deploy/postgres/sembrar-remoto.sh` carga la semilla ficticia de `app/datos_simulados/` con el rol administrador. Es idempotente: no duplica filas y solo crea las cuentas de prueba en local, test y staging; production no recibe cuentas ficticias. La carga de datos reales desde CSV sigue siendo otro issue.


## Migraciones

- Los archivos SQL están numerados por módulo, en la carpeta de cada módulo, y solo avanzan. Un orden de módulos declarado fija qué se aplica antes: identidad y acceso y auditoría primero.
- Un aplicador, que se ejecuta en la VPS dentro del CD, aplica en orden los archivos que aún no se han aplicado, cada uno en su transacción. Registra módulo, número y suma de verificación en una tabla de control, rechaza un archivo ya aplicado cuyo contenido cambió y se detiene ante el primer error.
- Se aplican con el rol administrador, distinto del de la aplicación, después del respaldo previo y antes de reiniciar las unidades.
- Cada migración funciona con el código que estaba en producción antes del despliegue: primero se agrega, después se usa y lo que deja de usarse se anula, no se elimina. Así volver a un `run_id` anterior del CI no deja la base inutilizable.
- El CI aplica todas las migraciones sobre una base vacía y corre las pruebas de políticas. Una prueba rechaza migraciones con DELETE, TRUNCATE o DROP sobre tablas o columnas con datos.
- Revertir una migración se hace con otra migración hacia adelante.

## Respaldos y reversión

- Antes de cada migración, `pg_dump` en formato personalizado (`-Fc`) de la base del entorno, con la fecha en el nombre, permisos 600 y el rol `traza_respaldo_<entorno>`. El CD comprueba que el archivo se pueda listar con `pg_restore --list` y que se restaure en una base temporal; si falla, no migra.
- El volcado se cifra con `age` y se publica fuera de la VPS como artefacto del CD; si `TRAZA_RESPALDO_DESTINO` está configurado, también se copia con `rclone`. La llave privada no está en la VPS: vive como secret `TRAZA_RESPALDO_PRIVADA` del Environment.
- Cada día, un `pg_dump` de cada base con el mismo procedimiento (cifrado y fuera de la VPS) queda pendiente de programar; el respaldo por migración ya sigue ese camino.
- Una restauración de prueba se ejecuta antes de cada migración en `traza_restore_*`, con `restaurar-prueba.sh`, y la base temporal se descarta. La restauración completa de un entorno parte del script de aprovisionamiento de roles, porque `pg_dump` de una base no incluye los roles, y termina con las pruebas de políticas.
- Límite del respaldo: la documentación de PostgreSQL señala que `pg_dump` no suele ser la herramienta de respaldo regular de una base en producción. Con un respaldo diario, la pérdida posible llega a las últimas 24 horas. Si un piloto exige menos, se agrega archivado continuo, que no forma parte de esta decisión.
- La reversión de código es volver a desplegar un `run_id` anterior del CI; ambos CD ya lo permiten. Los artefactos se conservan 7 días, así que una reversión más antigua exige volver a correr el CI sobre ese commit.
- La reversión de una migración se hace con otra migración hacia adelante, nunca borrando.

## Orden de un despliegue

Staging:

1. Un PR entra a `main` por la cola de merge, sin aprobación humana.
2. El CI correspondiente pasa completo sobre `main` y publica el artefacto.
3. El CD de staging se dispara al terminar el CI y despliega ese artefacto.

Production: quien despliega ejecuta `cd-api.yml` o `cd-frontend.yml` con el entorno `production` y, si hace falta, el `run_id`, y espera la aprobación del Environment.

Para la API, `cd-api.yml` hace, en los dos entornos:

1. Descarga el artefacto y genera `appsettings.json` con las variables no secretas y los secrets del entorno; falla si una clave secreta llega como variable y fija `datos.backend` en `postgres`.
2. Sube fuente y configuración al directorio del entorno, `/opt/transparencia-api-staging/` o `/opt/transparencia-api-production/`, y deja `appsettings.json` con permisos 600.
3. Crea o actualiza el entorno virtual e instala las dependencias.
4. Ejecuta `transparencia-deploy`, que valida el certificado de origen y los nombres de host, escribe el `server` TLS del entorno, valida `nginx -t`, reinicia la API y recarga Nginx.
5. Verifica `/api/health` por `127.0.0.1`, para no depender del certificado, y en staging que el corte público salga de la caché. La unidad del trabajador queda para #49.
6. Escribe el resumen del despliegue.

Para la base, `cd-db.yml` es manual y hace:

1. Descarga el artefacto de `ci-api.yml` en `main` y sube las migraciones a `migraciones/latest` sin tocar el código en ejecución.
2. Hace el respaldo previo, verifica que se pueda listar y restaurar, lo cifra y lo publica fuera de la VPS.
3. Aplica con el rol administrador las migraciones que aún no se han aplicado.
4. Carga la semilla ficticia con `deploy/postgres/sembrar-remoto.sh`; es idempotente y solo crea cuentas de prueba en staging.
5. Copia el respaldo cifrado fuera de la VPS y escribe el resumen.

## Datos de infraestructura sin verificar

Contrastado con `.github/workflows`, `deploy/vps` y el README del repositorio el 12 de diciembre de 2026.

| Dato | Qué dice el repositorio | Estado |
|---|---|---|
| Host de la API de staging | Staging y production comparten `api.arkoiot.com`; Nginx selecciona staging por el `Origin: https://staging.transparencia-1ih.pages.dev` | Falta confirmar en Cloudflare que el host tiene proxy activo y el certificado de origen lo cubre; no se usa un host nuevo |
| Modo TLS de Cloudflare para el dominio de la API | El repositorio ya exige Full (strict) en la documentación y el wrapper sirve TLS en el 443 | Falta verificar en el panel de Cloudflare que `api.arkoiot.com` esté en Full (strict) |
| Firewall del puerto 8000 | `actualizar-firewall-cloudflare.sh` cierra 80, 443, 8000 y 5432, y abre 443 solo a Cloudflare; `bootstrap-vps.sh` lo instala y lo aplica | Falta aplicarlo en la VPS y replicar la lista en el firewall de Hetzner Cloud |
| Capacidad, sistema operativo y arquitectura de la VPS | El repositorio no dice cuánta memoria y disco tiene, qué sistema operativo ni qué arquitectura, ni qué versión de `python3` trae | Sin dato. El CI prueba con Python 3.14 y se necesita 3.11 o superior en la VPS |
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
