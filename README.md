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
Makefile                      # make dev, db-up, migrar, sembrar, test
scripts/                      # generador de los datos simulados
docs/desarrollo/contratos.md  # Módulos, contratos, issues dueños y reglas de la capa de datos
deploy/vps/
  bootstrap-vps.sh            # Aprovisionamiento inicial del VPS (root)
  transparencia-deploy.sh     # Wrapper instalado en /usr/local/sbin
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

1. Push o PR sobre `main` que toque `frontend/**` → corre `ci-frontend.yml`.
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
| `"json"` (por defecto) | Los archivos de `src/app/datos_simulados/`, en memoria | Local, pruebas y staging mientras no haya base |
| `"postgres"` | PostgreSQL con PostGIS y RLS real | Cuando la base esté disponible |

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

Mientras el módulo identidad no entrega la autenticación real (#12), las rutas leen los claims de tres cabeceras. Solo existe con datos ficticios: el arranque la rechaza con `datos.backend` en `postgres` en producción, y se apaga con `seguridad.sesion_simulada` en `false`.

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
2. `api.arkoiot.com` debe enrutar a la VPS (Cloudflare Origin Rule al puerto 8000 o un túnel).
3. El puerto 8000 debe estar abierto en el firewall de Hetzner.
4. Si la UI es HTTPS, la API también debe servirse por HTTPS (Cloudflare lo resuelve al terminar TLS).

## API FastAPI en la VPS

### Endpoints

| Ruta          | Descripción                                                        |
| ------------- | ------------------------------------------------------------------ |
| `/api/health` | Estado del servicio, ambiente, timestamp y backend de datos activo. |
| `/api/hello`  | Mensaje configurado en `appsettings.json` y features del ambiente. |

### Cómo se despliega

La API es Python/FastAPI y corre con un **venv por ambiente**. No hay build de binarios: el CI valida la app y empaqueta el código fuente; el CD crea/actualiza el venv en la VPS con `requirements.txt`.

| Entorno      | Directorio                          | Servicio systemd               | Puerto local |
| ------------ | ----------------------------------- | ------------------------------ | ------------ |
| `production` | `/opt/transparencia-api-production` | `transparencia-api-production` | `3001`       |
| `staging`    | `/opt/transparencia-api-staging`    | `transparencia-api-staging`    | `5001`       |

**Nginx escucha en `:8000` y enruta según el header `Origin` de la UI.** Las APIs solo escuchan en `127.0.0.1`:

| Host (`server_name`) | `Origin` | Upstream |
| --- | --- | --- |
| `api.arkoiot.com`, `hackathon.arkoiot.com` | `https://hackathon.arkoiot.com` | `127.0.0.1:3001` (production) |
| `api.arkoiot.com`, `hackathon.arkoiot.com` | `https://transparencia-1ih.pages.dev` | `127.0.0.1:3001` (production) |
| `api.arkoiot.com`, `hackathon.arkoiot.com` | `https://staging.transparencia-1ih.pages.dev` | `127.0.0.1:5001` (staging) |
| `api.arkoiot.com`, `hackathon.arkoiot.com` | *(sin Origin / otro)* | `127.0.0.1:3001` (production) |

El mapeo vive en `/etc/nginx/sites-available/transparencia-api.conf`:

```nginx
map $http_origin $transparencia_api_upstream {
    default                                       http://127.0.0.1:3001;
    "https://hackathon.arkoiot.com"               http://127.0.0.1:3001;
    "https://transparencia-1ih.pages.dev"         http://127.0.0.1:3001;
    "https://staging.transparencia-1ih.pages.dev" http://127.0.0.1:5001;
    "http://localhost:5173"                       http://127.0.0.1:3001;
}
```

La API sigue aplicando CORS para el origen de la UI (`CORS_ALLOWED_ORIGINS`). El `Origin` lo envía el navegador; clientes sin `Origin` (curl, server-to-server) van a production por defecto.

Cada directorio contiene:

```
/opt/transparencia-api-<env>/
  src/                 # código fuente (FastAPI)
  venv/                # virtualenv con requirements.txt
  appsettings.json     # configuración del ambiente (0600, dueño hackathon)
```

Flujo del CD (`cd-api.yml`):

1. Descarga el artefacto `api-source` del CI (o del `run_id` indicado).
2. Genera `appsettings.json` a partir de `src/appsettings.example.json` y las variables del environment seleccionado.
3. Sube fuente y configuración a `/opt/transparencia-api-<env>/`.
4. En la VPS crea/actualiza `venv/` e instala `requirements.txt`; luego arranca `uvicorn app.main:app` con systemd.
5. Ejecuta `sudo /usr/local/sbin/transparencia-deploy <env> <server_name>`, que crea/actualiza la unidad systemd y el site de Nginx, valida `nginx -t` y reinicia el servicio.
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
- Las llaves de `appsettings.example.json` son de ejemplo y no protegen nada. Con `datos.backend` en `postgres` en producción, el arranque las rechaza.
- Las claves del template sin variable conservan su valor.
- Las variables que no existen como clave en el template se ignoran (`VPS_HOST`, `VPS_USER`, etc.).
- Los valores se convierten automáticamente: `true`/`false` → booleano, números → número, el resto → string.
- `environment` se fija al ambiente seleccionado, salvo que definas la variable `environment`.

También puedes usar **una sola variable** `APPSETTINGS_OVERRIDES` con pares `ruta=valor`, separados por `;` o saltos de línea, y rutas con puntos:

```
features.debug=false;greeting=Hola desde staging;database.url=postgres://usuario:password@127.0.0.1:5432/transparencia
```

Si el valor empieza con `{`, se interpreta como un objeto JSON y se aplica igual:

```
{"features":{"debug":false},"appName":"Transparencia API"}
```

Precedencia: template → variables individuales (`features__debug`, etc.) → secrets con nombre conocido → `APPSETTINGS_OVERRIDES`.

Ejemplo resultante con `appName=Transparencia API`, `greeting=Hola desde staging` y `APPSETTINGS_OVERRIDES=features.debug=false`:

```json
{
  "environment": "staging",
  "appName": "Transparencia API",
  "greeting": "Hola desde staging",
  "features": { "debug": false },
  "database": { "url": "postgres://usuario:password@127.0.0.1:5432/transparencia" }
}
```

Además, `lib/config.ts` relee el archivo en cada petición si cambia su `mtime`, así que también puedes ajustar valores manualmente sin reiniciar:

```bash
ssh hackathon@116.203.114.120
vi /opt/transparencia-api-staging/appsettings.json
curl http://127.0.0.1:5001/api/hello
```

> Un nuevo despliegue vuelve a generar el archivo desde el template + variables del environment, sobrescribiendo cambios manuales.

### Secrets y variables para la API (GitHub Environments)

El CD declara `environment: ${{ inputs.environment }}`, por lo que los valores se leen del environment **`staging`** o **`production`** según lo que elijas al ejecutar el workflow. Crea ambos en **Settings → Environments**.

**Variables por environment** (pestaña *Environment variables*):

| Variable               | `staging`                                | `production`                     |
| ---------------------- | ---------------------------------------- | -------------------------------- |
| `VPS_HOST`             | `116.203.114.120`                        | `116.203.114.120`                |
| `VPS_USER`             | `hackathon`                              | `hackathon`                      |
| `CORS_ALLOWED_ORIGINS` | `https://staging.transparencia-1ih.pages.dev` | `https://hackathon.arkoiot.com` |
| `NGINX_SERVER_NAME`    | `api.arkoiot.com,hackathon.arkoiot.com`  | `api.arkoiot.com,hackathon.arkoiot.com` |
| `NGINX_LISTEN_PORT`    | `8000`                                   | `8000`                           |
| `appName`              | `Transparencia API (staging)`            | `Transparencia API`              |
| `greeting`             | `Hello World Colombia GovTech (staging)` | `Hello World Colombia GovTech`   |
| `features__debug`      | `true`                                   | `false`                          |
| `database__url`        | `postgres://.../staging`                 | `postgres://.../production`      |
| `APPSETTINGS_OVERRIDES`| *(opcional, pares `ruta=valor`)*          | *(opcional)*                     |

Las variables de appsettings son opcionales: lo que no definas conserva el valor del template.

**Secrets por environment** (pestaña *Environment secrets*):

| Secret            | `staging`                                                 | `production`        |
| ----------------- | --------------------------------------------------------- | ------------------- |
| `VPS_SSH_KEY`     | Contenido de `C:\Users\USUARIO\.ssh\hackathon-deploy.pem` | La misma clave PEM  |
| `VPS_KNOWN_HOSTS` | Salida de `ssh-keyscan -H 116.203.114.120`                | La misma salida     |
| `DATABASE_URL`    | *(opcional)* `database.url`                               | *(opcional)*        |

> `GITHUB_TOKEN` es automático; no lo crees.
> Precedencia para `VPS_HOST` y `VPS_USER`: variable del environment → secret → valor por defecto.
> `CORS_ALLOWED_ORIGINS` admite varios orígenes separados por coma (o JSON si usas `cors__allowedOrigins`). `API_DOMAIN` se mantiene como alias de `CORS_ALLOWED_ORIGINS`.
> Precedencia para `appsettings.json`: template → variable → secret (`DATABASE_URL`) → `APPSETTINGS_OVERRIDES`.
> Los secrets no se pueden enumerar ni buscar dinámicamente. El fallback a secret en `appsettings.json` funciona solo con `DATABASE_URL`; si quieres otro valor sensible, hay que mapearlo en `cd-api.yml`.
> Si no quieres duplicar `VPS_SSH_KEY`, `VPS_KNOWN_HOSTS`, `VPS_HOST` o `VPS_USER`, puedes definirlos a nivel de repositorio: el environment tiene prioridad y, si no existe el valor allí, se usa el del repositorio.
> En `production` puedes activar **Required reviewers** para que el deploy espere aprobación.

### Aprovisionamiento del VPS (ya aplicado)

Se ejecutó una vez como root:

```bash
scp -r deploy/vps root@116.203.114.120:/tmp/govtech-bootstrap
ssh root@116.203.114.120 \
  'PUBLIC_KEY="$(cat /tmp/govtech-ci.pub)" bash /tmp/govtech-bootstrap/bootstrap-vps.sh'
```

Esto crea el usuario `hackathon`, las carpetas `/opt/transparencia-api-*`, instala Node 24 y Nginx, el wrapper `transparencia-deploy` y la regla sudoers:

```
hackathon ALL=(root) NOPASSWD: /usr/local/sbin/transparencia-deploy
```

### Notas de la VPS

- La clave pública de CI está en `/home/hackathon/.ssh/authorized_keys` (solo la PEM); la privada está en `C:\Users\USUARIO\.ssh\hackathon-deploy.pem` y **no** se versiona. El despliegue usa `hackathon`, nunca `root`.
- Las APIs escuchan solo en `127.0.0.1` (`3001` production, `5001` staging); Nginx escucha en `0.0.0.0:8000`. El puerto 8000 responde localmente, pero desde Internet da timeout: hay que habilitar **8000 en el firewall de Hetzner Cloud** (UFW está inactivo).
- `hackathon.arkoiot.com` y `api.arkoiot.com` resuelven a Cloudflare. Si el DNS está proxied (nube naranja), Cloudflare por defecto conecta al origen en 80/443: para llegar a `:8000` necesitas una **Origin Rule** que cambie el puerto de destino (o un registro DNS-only).
- `staging.transparencia-1ih.pages.dev` lo sirve Cloudflare Pages; las peticiones a ese host no llegan a la VPS. Para usarlo como host de la API de staging hace falta un proxy/túnel o un dominio propio.
- La UI está en HTTPS; llamar a `http://IP:8000` provoca **mixed content**. Para producción usa HTTPS (dominio + certificado o Cloudflare Tunnel/Origin Rule).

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
