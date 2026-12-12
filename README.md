# Transparencia - Colombia GovTech

Sitio de demostración desplegado en **Cloudflare Pages** y API en **Next.js** desplegada en una VPS con **Nginx + systemd**, con entornos de **staging** y **production**.

## Estructura

```
frontend/                     # Sitio Vite (demo "Hello World Colombia GovTech")
  index.html
  src/main.js                 # Resuelve el ambiente en runtime según el dominio
  src/style.css
  vite.config.js
  package.json
  package-lock.json
src/                          # API Next.js
  app/api/health/route.ts     # GET /api/health
  app/api/hello/route.ts      # GET /api/hello
  lib/config.ts               # Lee appsettings.json con recarga en caliente
  appsettings.example.json
deploy/vps/
  bootstrap-vps.sh            # Aprovisionamiento inicial del VPS (root)
  transparencia-deploy.sh     # Wrapper instalado en /usr/local/sbin
.github/workflows/
  ci-frontend.yml             # Build + artefacto frontend-build
  cd-frontend.yml             # Deploy manual a Cloudflare Pages (staging / production)
  ci-api.yml                  # Build de validación + artefacto api-source
  cd-api.yml                  # Deploy manual de la API a la VPS (staging / production)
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

## API Next.js en la VPS

### Endpoints

| Ruta          | Descripción                                                        |
| ------------- | ------------------------------------------------------------------ |
| `/api/health` | Estado del servicio, ambiente y timestamp.                         |
| `/api/hello`  | Mensaje configurado en `appsettings.json` y features del ambiente. |

### Cómo se despliega

La VPS es **aarch64**, por lo que la API **se compila en el propio servidor** (arm64) a partir del código fuente; el artefacto de CI (`api-source`) solo viaja como fuente, no como binario.

| Entorno      | Directorio                          | Servicio systemd               | Puerto local |
| ------------ | ----------------------------------- | ------------------------------ | ------------ |
| `production` | `/opt/transparencia-api-production` | `transparencia-api-production` | `3000`       |
| `staging`    | `/opt/transparencia-api-staging`    | `transparencia-api-staging`    | `3001`       |

Cada directorio contiene:

```
/opt/transparencia-api-<env>/
  src/                 # código fuente
  server/              # salida standalone de Next.js (lo que ejecuta systemd)
  appsettings.json     # configuración del ambiente (0600, dueño hackathon)
```

Flujo del CD (`cd-api.yml`):

1. Descarga el artefacto `api-source` del CI (o del `run_id` indicado).
2. Escribe `appsettings.json` con el secret `APPSETTINGS_STAGING` / `APPSETTINGS_PRODUCTION`.
3. Sube fuente y configuración a `/opt/transparencia-api-<env>/`.
4. Ejecuta `npm ci && npm run build` en la VPS y prepara `server/`.
5. Ejecuta `sudo /usr/local/sbin/transparencia-deploy <env> <dominio>`, que crea/actualiza la unidad systemd y el site de Nginx, valida `nginx -t` y reinicia el servicio.
6. Verifica `http://127.0.0.1:<puerto>/api/health`.

### Configuración en caliente (`appsettings.json`)

`lib/config.ts` lee el archivo en cada petición y lo recarga si cambia el `mtime`, así que puedes actualizar valores sin reiniciar el servicio:

```bash
ssh hackathon@116.203.114.120
vi /opt/transparencia-api-staging/appsettings.json
curl http://127.0.0.1:3001/api/hello
```

Para el despliegue, la fuente de verdad es el secret con el JSON completo. Ejemplo:

```json
{
  "environment": "staging",
  "appName": "Transparencia API",
  "greeting": "Hello World Colombia GovTech (staging)",
  "features": { "debug": true },
  "database": { "url": "postgres://usuario:password@127.0.0.1:5432/transparencia" }
}
```

### Secrets y variables para la API

**Secrets** (Settings → Secrets and variables → Actions → Secrets):

| Secret                   | Contenido                                                              |
| ------------------------ | ---------------------------------------------------------------------- |
| `VPS_SSH_KEY`            | Clave privada SSH del usuario `hackathon` (contenido completo).        |
| `VPS_KNOWN_HOSTS`        | Salida de `ssh-keyscan -H 116.203.114.120` (recomendado).              |
| `APPSETTINGS_STAGING`    | JSON completo de configuración para staging.                            |
| `APPSETTINGS_PRODUCTION` | JSON completo de configuración para production.                         |

**Variables** (pestaña Variables):

| Variable                | Default           | Descripción                                                       |
| ----------------------- | ----------------- | ----------------------------------------------------------------- |
| `VPS_HOST`              | `116.203.114.120` | IP o host de la VPS.                                              |
| `VPS_USER`              | `hackathon`       | Usuario de despliegue.                                            |
| `API_DOMAIN_STAGING`    | `_`               | `server_name` de Nginx para staging (ej. `api-staging.midominio.com`). |
| `API_DOMAIN_PRODUCTION` | `_`               | `server_name` de Nginx para production (ej. `api.midominio.com`).      |

> Si ambos dominios quedan en `_`, Nginx tendrá dos servidores por defecto en el puerto 80 y solo uno responderá según el orden. Define dominios distintos en cuanto los tengas.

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

- La clave pública de CI está en `/home/hackathon/.ssh/authorized_keys`; la privada se generó en `C:\Users\USUARIO\.ssh\transparencia_deploy` y **no** se versiona.
- El puerto 80 responde localmente (probado con `curl http://127.0.0.1/api/health`), pero desde Internet da timeout: hay que habilitar **80/443 en el firewall de Hetzner Cloud** (UFW está inactivo y no hay reglas iptables que bloqueen).

## Notas

- El repositorio usa **SHA-256** como formato de objetos. Los runners de GitHub inicializan git en SHA-1, por lo que los CIs definen `GIT_DEFAULT_HASH: sha256` para que `actions/checkout` pueda resolver el commit. Si el repo se migra a SHA-1, elimina esa variable.
- El badge del sitio muestra el ambiente (`local`, `staging` o `production`) detectado por el dominio; `VITE_APP_ENV` permite forzarlo en un build manual.
- El despliegue manual sin `run_id` toma la última ejecución exitosa de `ci-frontend.yml` en `main`.
- Los artefactos se retienen 7 días.
- `workflow_dispatch` solo aparece si el workflow existe en la rama por defecto del repositorio.
