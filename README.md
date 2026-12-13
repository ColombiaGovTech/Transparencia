# Transparencia - Colombia GovTech

Sitio de demostración desplegado en **Cloudflare Pages** y API en **FastAPI** desplegada en una VPS con **Nginx + systemd**, con entornos de **staging** y **production**.

## Estructura

```
frontend/                     # Sitio Vite (demo "Hello World Colombia GovTech")
  index.html
  src/main.js                 # Resuelve el ambiente en runtime según el dominio
  src/style.css
  vite.config.js
  package.json
  package-lock.json
src/                          # API FastAPI (monolito modular)
  app/main.py                 # /api/health, /api/hello y los routers de los módulos
  app/trabajador.py           # Proceso trabajador independiente (puntaje en segundo plano)
  app/config.py               # Lee appsettings.json con recarga en caliente
  app/cors.py                 # CORS por Origin
  app/nucleo/                 # Lo común: configuración validada, datos, eventos, seudónimo, migrador
  app/modulos/MODULO/         # Ocho módulos: contrato.py, rutas.py y migraciones/
  app/datos_simulados/        # Datos ficticios en JSON (backend "json")
  db/migraciones/             # SQL base del núcleo (roles, RLS, auditoría)
  tests/                      # pytest
  requirements.txt            # dependencias de la API
  requirements-dev.txt        # pytest y httpx
  appsettings.example.json
docker-compose.yml            # PostgreSQL con PostGIS local (127.0.0.1:54340)
docker-compose.local.yml      # Stack local completo: db + db-init + api + frontend
deploy/docker/                # Dockerfiles y scripts de arranque solo para desarrollo local
Makefile                      # make dev, db-up, migrar, sembrar, test
scripts/                      # generador de los datos simulados
docs/desarrollo/contratos.md  # Módulos, contratos, issues dueños y reglas de la capa de datos
deploy/vps/
  bootstrap-vps.sh            # Aprovisionamiento inicial del VPS (root)
  transparencia-deploy.sh     # Wrapper instalado en /usr/local/sbin
  actualizar-firewall-cloudflare.sh # 443 solo Cloudflare; cierra 80, 8000 y 5432
  README.md                   # Certificado de origen, hosts y firewall
deploy/postgres/
  instalar.sh                 # PostgreSQL 18 + PostGIS 3.7 + age y verificador de restauración (root)
  roles.sql                   # Roles compartidos del clúster (sin login)
  provision.sh                # Bases, roles por entorno, extensiones, permisos y contraseñas
  migrar-remoto.sh            # Respaldo cifrado, restauración de prueba y migraciones desde el CD
  restaurar-prueba.sh         # Restaura un volcado en una base temporal (root)
  preparar-ci.sh              # PostgreSQL del CI con dueño NOSUPERUSER
.github/workflows/
  ci-frontend.yml             # Build + artefacto frontend-build
  cd-frontend.yml             # Deploy manual a Cloudflare Pages (staging / production)
  ci-api.yml                  # Pruebas, lint, tipos, auditoría, gitleaks + artefacto api-source
  cd-api.yml                  # Staging automático; production manual de la API
  ci-db.yml                   # Migraciones y pruebas sobre PostGIS desechable
  cd-db.yml                   # Respaldo cifrado + restauración + migraciones en la VPS
```

## Cómo funcionan los entornos

Igual que en DengueAlertas, **no hay ramas Git por entorno**: siempre se trabaja sobre `main` y el entorno se elige al ejecutar el CD. Lo que cambia es el **branch de Cloudflare Pages** con el que Wrangler publica:

| Entorno (`environment`) | Branch de Cloudflare Pages | URL                                        |
| ----------------------- | -------------------------- | ------------------------------------------ |
| `production`            | `main`                     | `https://<proyecto>.pages.dev`             |
| `staging`               | `staging`                  | `https://staging.<proyecto>.pages.dev`     |

### Flujo

1. Un push a `main` que toque `frontend/**`, o la entrada en la cola de merge, corre `ci-frontend.yml`. Las ramas de PR no disparan el CI: el build se valida al entrar a la cola.
2. El CI compila `frontend/dist/` y lo publica como artefacto `frontend-build`.
3. Se ejecuta `cd-frontend.yml` manualmente (`workflow_dispatch`) eligiendo `staging` o `production`.
4. El CD descarga el artefacto (del `run_id` indicado o del último CI exitoso de `main`) y lo despliega con Wrangler en el branch correspondiente.

## Configuración en GitHub

### 1. Secrets del repositorio

| Secret                  | Descripción                                                        |
| ----------------------- | ------------------------------------------------------------------ |
| `CLOUDFLARE_API_TOKEN`  | Token con permiso **Cloudflare Pages: Edit** y **Account: Read**.  |
| `CLOUDFLARE_ACCOUNT_ID` | ID de la cuenta de Cloudflare.                                     |

### 2. Variable opcional

| Variable                  | Default         | Descripción                               |
| ------------------------- | --------------- | ----------------------------------------- |
| `CLOUDFLARE_PROJECT_NAME` | `transparencia` | Nombre del proyecto en Cloudflare Pages.  |

### 3. Proyecto en Cloudflare Pages

No es necesario crearlo a mano: el CD verifica si el proyecto existe y, si no, lo crea automáticamente en el primer despliegue con `main` como rama de producción. Si prefieres crearlo antes, puedes ejecutar:

```bash
npx wrangler pages project create transparencia --production-branch=main
```

## Desarrollo local

### Todo en uno con Docker Compose (db + API + frontend)

Si tienes Docker instalado, puedes levantar **PostgreSQL/PostGIS, la API (Python 3.14) y el frontend (Vite/Node 24)** con datos ficticios sin instalar Python ni Node en tu máquina:

```bash
docker compose -f docker-compose.local.yml up --build
```

- **Frontend:** `http://localhost:5173`
- **API:** `http://localhost:5001/api/health`
- **PostgreSQL/PostGIS:** `127.0.0.1:54340`

Por defecto usa PostgreSQL/PostGIS (`postgres`): el servicio `db-init` aplica `deploy/postgres/roles.sql`, ejecuta las migraciones y carga las semillas ficticias de forma idempotente, y la API se conecta usando únicamente el rol `traza_conexion` (respetando RLS). `docker-compose.yml` y `make db-up` siguen funcionando sin cambios para levantar solo la base.

Para alternar al backend en memoria (`json`, útil para pruebas sin base o para comparar ambos backends):

```powershell
# PowerShell
$env:TRAZA_DATOS_BACKEND = "json"; docker compose -f docker-compose.local.yml up
```

Para probar integraciones externas en local (Telegram Bot por long polling sin túnel, Anthropic o Azure AI Speech) sin tocar archivos versionados:

```powershell
Copy-Item .env.local.example .env.local   # edita .env.local (ignorado por git y Docker)
docker compose -f docker-compose.local.yml up --build
```

Para detener los contenedores conservando el volumen de PostgreSQL:

```bash
docker compose -f docker-compose.local.yml down
```

### Frontend local (sin Docker)

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173
npm run build      # genera frontend/dist/
npm run preview    # sirve el build
```

### API local (FastAPI)

Requiere Python 3.11 o superior. La API arranca con **datos simulados en archivos JSON, sin base de datos**. El entorno virtual va fuera del repositorio y de carpetas sincronizadas (OneDrive, Dropbox).

```bash
make instalar   # crea ~/.venvs/traza e instala src/requirements-dev.txt
make dev        # http://127.0.0.1:5001/api/health
make test       # todas las pruebas
```

Sin `make` (PowerShell):

```powershell
python -m venv $HOME\.venvs\traza
& $HOME\.venvs\traza\Scripts\pip install -r src\requirements-dev.txt
cd src
$env:APPSETTINGS_PATH="appsettings.example.json"
& $HOME\.venvs\traza\Scripts\python -m uvicorn app.main:app --reload --port 5001
```

Si existe `src/appsettings.json` (lo ignora git), `make dev` usa ese archivo; si no, `appsettings.example.json`. Sin ninguno, la API arranca con valores locales.

#### Backend de datos, JSON o PostgreSQL

`datos.backend` en `appsettings.json` elige dónde viven los datos. Los módulos no saben cuál está activo: piden una sesión a `app.nucleo.datos` y trabajan con el repositorio de su módulo. `/api/health` informa el backend activo en `datos.backend`.

| Valor | Qué usa | Cuándo |
| --- | --- | --- |
| `"json"` (por defecto en la plantilla) | Los archivos de `src/app/datos_simulados/`, en memoria | Pruebas y desarrollo local sin base |
| `"postgres"` | PostgreSQL con PostGIS y RLS real | Staging, production y el stack local de Docker Compose |

La API de **staging y production** se despliega con `datos.backend` en `postgres`: `cd-api.yml` lo fija al generar `appsettings.json` y `cd-db.yml` aplica migraciones y carga la semilla ficticia. Los JSON quedan para las pruebas y para desarrollo local sin base; el stack `docker-compose.local.yml` también usa PostgreSQL por defecto.

Con `json`:

- Los datos son ficticios y cada archivo lo declara en su encabezado. Hay uno por tabla: `organizaciones`, `usuarios`, `entregadores`, `beneficiarios`, `negocios`, `zonas`, `programas`, `jornadas`, `entregas` y `registros_ayuda`. Sus columnas son exactamente las de las tablas SQL, así que pasar a PostgreSQL es cargar esos mismos archivos con `make sembrar`.
- Las escrituras viven en memoria. Con `datos.json_persistir` en `true` y una ruta en `datos.json_ruta_estado` (fuera del repositorio) se guardan en ese archivo, solo las filas que cambiaron. Los JSON de semilla nunca se reescriben. Para volver al estado inicial se borra el archivo de estado.
- Las reglas son las mismas que en PostgreSQL: cada organización ve solo lo suyo, nada se borra (se anula con fecha, autor y motivo), la auditoría solo agrega y encadena su hash, y el documento y el contacto nunca están en claro.
- Para regenerar los archivos de semilla: `make datos-simulados`.

Para usar PostgreSQL en local:

```bash
make db-up       # docker compose: PostGIS 3.6 en 127.0.0.1:54340 (imagen multiarquitectura)
make migrar      # aplica src/db/migraciones y las de cada módulo
make sembrar     # carga los JSON simulados
cp src/appsettings.example.json src/appsettings.json   # y poner "datos": {"backend": "postgres"}
make dev
```

La credencial del administrador de la base solo se usa en `make migrar` y `make sembrar` (variable `TRAZA_ADMIN_DATABASE_URL`); no va en `appsettings.json`. La aplicación se conecta con el rol `traza_conexion`, que por sí mismo no lee nada: cada transacción asume el rol de aplicación y fija los claims. `make db-down` detiene la base y conserva el volumen.

#### Sesión simulada

Mientras el módulo identidad no entrega la autenticación real (#12), las rutas pueden leer los claims de tres cabeceras. Solo existe con datos ficticios: el arranque la rechaza fuera de local, test y staging, y `cd-api.yml` la deja en `false` para production. En local y staging se apaga con `seguridad.sesion_simulada` en `false`.

| Cabecera | Valor |
| --- | --- |
| `X-Traza-Usuario` | `usuario_id` del usuario |
| `X-Traza-Organizacion` | `organizacion_id` |
| `X-Traza-Rol` | `entidad`, `entregador`, `comerciante`, `admin` o `consulta` |

```bash
curl http://127.0.0.1:5001/api/identidad/beneficiarios \
  -H "X-Traza-Usuario: e0381089-5cca-5a3b-9a1f-aece60b587f6" \
  -H "X-Traza-Organizacion: b595d26b-c236-58b1-baf0-af13cb3b461a" \
  -H "X-Traza-Rol: entidad"
```

| Persona ficticia | Rol | `X-Traza-Usuario` | `X-Traza-Organizacion` |
| --- | --- | --- | --- |
| Analista de la Alcaldía | `entidad` | `e0381089-5cca-5a3b-9a1f-aece60b587f6` | `b595d26b-c236-58b1-baf0-af13cb3b461a` |
| Administrador de la Alcaldía | `admin` | `68e45615-0412-5f7c-b9fa-0e88e6c0e4e0` | `b595d26b-c236-58b1-baf0-af13cb3b461a` |
| Entregador | `entregador` | `f48cb050-c165-58d8-b2a1-b86f69fffc3b` | `b595d26b-c236-58b1-baf0-af13cb3b461a` |
| Comerciante (Juan) | `comerciante` | `9779a7af-efa4-54cd-bfcc-594ab8a1234c` | `b595d26b-c236-58b1-baf0-af13cb3b461a` |
| Veedor de la Alcaldía (solo lectura) | `consulta` | `3ce22fe8-041a-5211-9421-abd93971fb58` | `b595d26b-c236-58b1-baf0-af13cb3b461a` |
| Analista de la Fundación | `entidad` | `b50b8d70-8574-5439-8ac8-191b34215405` | `8437789b-be36-5c2e-8f74-1974fa1e3deb` |

Cada módulo expone hoy sus lecturas bajo `/api/MODULO/...` (por ejemplo `/api/identidad/beneficiarios`, `/api/registro/negocios`, `/api/observatorio/zonas`). Las respuestas nunca incluyen el seudónimo del documento, su versión de llave ni el contacto cifrado.

#### Pruebas y migraciones

```bash
cd src && pytest                   # JSON siempre; PostgreSQL si hay base (make db-up)
cd src && pytest -m "not postgres" # solo lo que no necesita base
```

Las pruebas de PostgreSQL se saltan, con el motivo en el resumen, si no hay base. Crean bases desechables `traza_test_*` a partir de una plantilla y las sueltan al terminar; la base de desarrollo no se toca. Esas pruebas solo corren si `TRAZA_TEST_ADMIN_URL` nombra el servidor de pruebas: `make test` la pone con la base de `make db-up` (cámbiela con `make test TEST_ADMIN_URL=...`); con `pytest` a secas y sin la variable, se saltan con el motivo, y en el CI faltar la variable es un error. Toda prueba que toca PostgreSQL lleva la marca `postgres`, así que `-m "not postgres"` no toca ninguna base.

El CI corre solo el subconjunto marcado `ci_api`/`ci_db` (contratos, seguridad, RLS, migraciones y rutas críticas) para no tardar más de 15 minutos, y solo en `push` a `main` o en la cola de merge; las ramas de PR no lanzan tests. **Antes de fusionar, el agente corre la suite completa en local**:

```bash
make test        # o: cd src && pytest
```

Las migraciones son SQL numerado (`NNNN_descripcion.sql`) que solo avanza: primero `src/db/migraciones/` y luego `app/modulos/MODULO/migraciones/`. Una migración ya aplicada no se edita (se escribe otra) y ninguna puede usar DELETE, TRUNCATE ni DROP TABLE o COLUMN. Detalle de módulos y contratos en [docs/desarrollo/contratos.md](./docs/desarrollo/contratos.md).

### Consumo de la API desde la UI

La interfaz consume `VITE_API_BASE_URL` (por defecto `https://api.arkoiot.com`) y muestra:

- `greeting` configurado en el environment de la API.
- ambiente (`staging` / `production`).
- nombre del servicio y `features`.

Puedes apuntar a otra API en build:

```bash
# PowerShell
$env:VITE_API_BASE_URL="http://127.0.0.1:5001"; npm run build
```

Requisitos para que la UI vea los datos:

1. La API debe permitir el origen de la UI en `CORS_ALLOWED_ORIGINS` (por ejemplo `https://transparencia-1ih.pages.dev`).
2. `api.arkoiot.com` debe enrutar a la VPS con proxy activo en Cloudflare. Staging se sirve por el mismo host y se selecciona con el `Origin` de su UI.
3. El firewall de la VPS debe aceptar el 443 solo desde los rangos de Cloudflare; el 80, 8000 y 5432 quedan cerrados.
4. Nginx presenta el certificado de origen de Cloudflare en el 443 y Cloudflare usa el modo Full (strict).

## API FastAPI en la VPS

### Endpoints

| Ruta          | Descripción                                                        |
| ------------- | ------------------------------------------------------------------ |
| `/api/health` | Estado del servicio, ambiente, timestamp y backend de datos activo. |
| `/api/hello`  | Mensaje configurado en `appsettings.json` y features del ambiente. |

### Cómo se despliega

La API es Python/FastAPI (CI en **Python 3.14** con pruebas de API y de PostgreSQL/PostGIS separadas, `pytest-xdist`, `ruff`, `mypy`, `pip-audit` y `gitleaks`) y corre con un **venv por ambiente**. Staging se despliega automáticamente cuando `ci-api.yml` termina en verde sobre `main`; production se despliega a mano con aprobación del Environment.

| Entorno      | Directorio                          | Servicios systemd                                                    | Puerto local | Host Nginx por defecto    |
| ------------ | ----------------------------------- | -------------------------------------------------------------------- | ------------ | ------------------------- |
| `production` | `/opt/transparencia-api-production` | `transparencia-api-production` y `transparencia-worker-production`   | `3001`       | `api.arkoiot.com`         |
| `staging`    | `/opt/transparencia-api-staging`    | `transparencia-api-staging` y `transparencia-worker-staging`         | `5001`       | `staging-api.arkoiot.com` |

**Nginx escucha en `:443` con el certificado de origen de Cloudflare y enruta por el `Origin` de la UI.** Las APIs solo escuchan en `127.0.0.1`:

| Host (`server_name`) | `Origin` | Upstream |
| --- | --- | --- |
| `api.arkoiot.com`, `hackathon.arkoiot.com` | `https://staging.transparencia-1ih.pages.dev` | `127.0.0.1:5001` (staging) |
| `api.arkoiot.com`, `hackathon.arkoiot.com` | `https://hackathon.arkoiot.com`, `https://transparencia-1ih.pages.dev`, sin `Origin` u otro | `127.0.0.1:3001` (production) |

El sitio por defecto responde 444 a cualquier otro host. El certificado de origen se instala en `/etc/nginx/tls/origin.crt` y `/etc/nginx/tls/origin.key`, con permisos 600 de root, fuera del repositorio y del CD. La guía de instalación, firewall y verificación está en [`deploy/vps/README.md`](deploy/vps/README.md).

La API sigue aplicando CORS para el origen de la UI (`CORS_ALLOWED_ORIGINS`). El `Origin` lo envía el navegador; clientes sin `Origin` (curl, server-to-server) van a production por defecto.

Cada directorio contiene:

```
/opt/transparencia-api-<env>/
  src/                 # código fuente (FastAPI + app/trabajador.py)
  venv/                # virtualenv con requirements.txt
  appsettings.json     # configuración del ambiente (0600, dueño hackathon)
```

Flujo del CD (`cd-api.yml`):

1. Descarga el artefacto `api-source` del CI (automático en staging tras `ci-api.yml` en `main`; manual con `run_id` opcional en production).
2. Genera `appsettings.json` a partir de `src/appsettings.example.json` y las variables/secrets del environment seleccionado.
3. Sube fuente y configuración a `/opt/transparencia-api-<env>/`.
4. En la VPS crea/actualiza `venv/` e instala `requirements.txt`; luego arranca `uvicorn app.main:app` con systemd.
5. Ejecuta `sudo /usr/local/sbin/transparencia-deploy <env> <server_name> 443 <cert> <key>`, que valida el certificado y los nombres, crea/actualiza la unidad systemd y el site TLS, valida `nginx -t` y solo entonces reinicia el servicio.
6. Verifica `http://127.0.0.1:<puerto>/api/health`.

### Configuración en caliente (`appsettings.json`)

El pipeline **parte de `src/appsettings.example.json`** y sobrescribe las claves con las variables del GitHub Environment. No hay que mantener un JSON completo como secret.

Convención de nombres:

| Clave en el template    | Variable del environment |
| ----------------------- | ------------------------ |
| `appName`               | `appName`                |
| `greeting`              | `greeting`               |
| `features.debug`        | `features__debug`        |
| `database.url`          | `database__url`          |
| `datos.backend`         | `datos__backend`         |
| `seguridad.sesion_simulada` | `seguridad__sesion_simulada` |
| `seguridad.seudonimo.llaves.1` | `seguridad__seudonimo__llaves__1` |
| `seguridad.cifrado.llaves.1` | `seguridad__cifrado__llaves__1` |

- Las claves anidadas se separan con `__`.
- Al arrancar, la API valida las claves obligatorias. Si falta alguna se detiene y registra solo sus nombres, nunca sus valores.
- Las llaves de `appsettings.example.json` son de ejemplo y no protegen nada. En production el arranque las rechaza.
- Las claves del template sin variable conservan su valor.
- Las variables que no existen como clave en el template se ignoran (`VPS_HOST`, `VPS_USER`, etc.).
- Los valores se convierten automáticamente: `true`/`false` → booleano, números → número, el resto → string.
- `environment` se fija al ambiente seleccionado, salvo que definas la variable `environment`.

Las llaves (`database.url`, `seguridad.seudonimo.*`, `seguridad.cifrado.*`, `seguridad.indice_ciego.*`, `seguridad.sesion.*`) **no se aceptan como variables**: el CD falla si intentas fijarlas por variable o por `APPSETTINGS_OVERRIDES`. Van como secrets del Environment con los nombres de la tabla de secrets.

También puedes usar **una sola variable** `APPSETTINGS_OVERRIDES` con pares `ruta=valor` para claves no secretas, separados por `;` o saltos de línea, y rutas con puntos:

```
features.debug=false;greeting=Hola desde staging;appName=Transparencia API
```

Si el valor empieza con `{`, se interpreta como un objeto JSON y se aplica igual:

```
{"features":{"debug":false},"appName":"Transparencia API"}
```

Precedencia: template → variables individuales no secretas (`features__debug`, etc.) → secrets con nombre conocido. `APPSETTINGS_OVERRIDES` se aplica después, pero se rechaza si intenta fijar una clave secreta.

Ejemplo resultante con `appName=Transparencia API`, `greeting=Hola desde staging` y `APPSETTINGS_OVERRIDES=features.debug=false`:

```json
{
  "environment": "staging",
  "appName": "Transparencia API",
  "greeting": "Hola desde staging",
  "features": { "debug": false }
}
```

Además, `src/app/config.py` relee el archivo si cambia su `mtime`, así que un ajuste manual no exige reiniciar la API:

```bash
ssh hackathon@116.203.114.120
vi /opt/transparencia-api-staging/appsettings.json
curl http://127.0.0.1:5001/api/hello
```

> Un nuevo despliegue vuelve a generar el archivo desde el template y las variables/secrets del environment, sobrescribiendo cambios manuales. El archivo queda con permisos 600.

### Secrets y variables para la API (GitHub Environments)

El CD declara `environment: ${{ inputs.environment }}`, por lo que los valores se leen del environment **`staging`** o **`production`** según lo que elijas al ejecutar el workflow. Crea ambos en **Settings → Environments**.

**Variables por environment** (pestaña *Environment variables*):

| Variable | `staging` | `production` |
| --- | --- | --- |
| `VPS_HOST` | `116.203.114.120` | `116.203.114.120` |
| `VPS_USER` | `hackathon` | `hackathon` |
| `CORS_ALLOWED_ORIGINS` | `https://staging.transparencia-1ih.pages.dev` | `https://hackathon.arkoiot.com` |
| `NGINX_SERVER_NAME` | `api.arkoiot.com,hackathon.arkoiot.com` | `api.arkoiot.com,hackathon.arkoiot.com` |
| `NGINX_LISTEN_PORT` | `443` | `443` |
| `TLS_CERT_PATH` | `/etc/nginx/tls/origin.crt` | `/etc/nginx/tls/origin.crt` |
| `TLS_KEY_PATH` | `/etc/nginx/tls/origin.key` | `/etc/nginx/tls/origin.key` |
| `appName` | `Transparencia API (staging)` | `Transparencia API` |
| `greeting` | `Hello World Colombia GovTech (staging)` | `Hello World Colombia GovTech` |
| `features__debug` | `true` | `false` |
| `SEGURIDAD__SESION_SIMULADA` | `true` | `false` |
| `APPSETTINGS_OVERRIDES` | *(opcional, solo claves no secretas)* | *(opcional, solo claves no secretas)* |

Las variables de appsettings son opcionales: lo que no definas conserva el valor del template. Una variable que intente fijar `database.url`, `seguridad.*` o una llave de conversación, IA o transcripción hace fallar el CD: esas claves solo se aceptan como secrets.

**Secrets por environment** (pestaña *Environment secrets*):

| Secret | Contenido |
| --- | --- |
| `VPS_SSH_KEY` | Contenido de `C:\Users\USUARIO\.ssh\hackathon-deploy.pem` |
| `VPS_KNOWN_HOSTS` | Salida de `ssh-keyscan -H 116.203.114.120` |
| `DATABASE_URL` | URL del rol de aplicación de la base del entorno |
| `TRAZA_SEUDONIMO_LLAVE_V1` | Llave HMAC del documento, 32 bytes en base64 |
| `TRAZA_CIFRADO_LLAVE_V1` | Llave maestra del cifrado por campo, 32 bytes en base64 |
| `TRAZA_INDICE_CIEGO_LLAVE_V1` | Llave HMAC del teléfono y el correo |
| `TRAZA_SESION_LLAVE_V1` | Llave de sesiones, CSRF y pimienta de claves |

> `GITHUB_TOKEN` es automático; no lo crees.
> Precedencia para `VPS_HOST` y `VPS_USER`: variable del environment → secret → valor por defecto.
> Para `appsettings.json`: el template fija las claves no secretas y los secrets anteriores las sobrescriben; `APPSETTINGS_OVERRIDES` solo puede tocar claves no secretas.
> `VPS_KNOWN_HOSTS` es obligatorio: el CD falla antes de conectar si falta y no usa `ssh-keyscan`.
> En `production` puedes activar **Required reviewers** para que el deploy espere aprobación.

### Aprovisionamiento del VPS (ya aplicado)

Se ejecutó una vez como root:

```bash
scp -r deploy/vps root@116.203.114.120:/tmp/govtech-bootstrap
ssh root@116.203.114.120 \
  'PUBLIC_KEY="$(cat /tmp/govtech-ci.pub)" bash /tmp/govtech-bootstrap/bootstrap-vps.sh'
```

Esto crea el usuario `hackathon`, las carpetas `/opt/transparencia-api-*`, instala Python, Nginx y ufw, el wrapper `transparencia-deploy`, el script `transparencia-firewall`, el directorio `/etc/nginx/tls` y la regla sudoers:

```
hackathon ALL=(root) NOPASSWD: /usr/local/sbin/transparencia-deploy
```

La guía para el certificado de origen, los nombres de host y el firewall está en [`deploy/vps/README.md`](deploy/vps/README.md).

### Notas de la VPS

- La clave pública de CI está en `/home/hackathon/.ssh/authorized_keys` (solo la PEM); la privada está en `C:\Users\USUARIO\.ssh\hackathon-deploy.pem` y **no** se versiona. El despliegue usa `hackathon`, nunca `root`.
- Las APIs escuchan solo en `127.0.0.1` (`3001` production, `5001` staging); Nginx escucha en `0.0.0.0:443` con el certificado de origen. Los puertos 80, 8000 y 5432 quedan cerrados.
- `api.arkoiot.com` y `hackathon.arkoiot.com` son los hosts de la API; staging y production comparten host y Nginx elige la API por el `Origin` de la UI. Los hosts deben estar en la zona de Cloudflare con proxy activo y cubiertos por el certificado de origen.
- Staging no tiene un host propio: se sirve por `api.arkoiot.com` y se selecciona con `Origin: https://staging.transparencia-1ih.pages.dev`. Un cliente sin `Origin` cae en production.
- Cloudflare debe usar **Full (strict)** solo cuando el certificado instalado sea el Origin CA real. Un certificado autofirmado es solo para validar el pipeline: Full (strict) lo rechaza y, hasta instalar el real, el tráfico externo debe seguir por el sitio legado de 8000.
- Si usas `cloudflared`, apunta el origen del túnel a `https://127.0.0.1:443` con `noTLSVerify: true` o con el nombre de origen configurado; el túnel ya cifra el tramo.

## Medición del perfil de gama baja (Lighthouse)

Para verificar el presupuesto de rendimiento del MVP (`docs/producto/mvp-traza.md`) sobre el formulario web sin JavaScript (`/api/registro/web`) u otra vista móvil, ejecuta 3 corridas en modo móvil por defecto y toma la mediana de LCP, INP y bytes transferidos:

```bash
for i in 1 2 3; do
  npx --yes lighthouse http://127.0.0.1:5001/api/registro/web \
    --preset=perf \
    --form-factor=mobile \
    --chrome-flags="--headless=new --no-sandbox" \
    --output=json \
    --output-path="/tmp/lh-registro-$i.json"
done
```

## Notas

- El repositorio usa **SHA-256** como formato de objetos. Los runners de GitHub inicializan git en SHA-1, por lo que los CIs definen `GIT_DEFAULT_HASH: sha256` para que `actions/checkout` pueda resolver el commit. Si el repo se migra a SHA-1, elimina esa variable.
- El badge del sitio muestra el ambiente (`local`, `staging` o `production`) detectado por el dominio; `VITE_APP_ENV` permite forzarlo en un build manual.
- El despliegue manual sin `run_id` toma la última ejecución exitosa de `ci-frontend.yml` en `main`.
- Los artefactos se retienen 7 días.
- `workflow_dispatch` solo aparece si el workflow existe en la rama por defecto del repositorio.
