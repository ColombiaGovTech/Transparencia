# Transparencia - Colombia GovTech

Sitio de demostración con pipeline de CI/CD hacia **Cloudflare Pages**, con despliegue a los entornos **staging** y **production**.

## Estructura

```
frontend/                     # Sitio Vite (demo "Hello World Colombia GovTech")
  index.html
  src/main.js                 # Resuelve el ambiente en runtime según el dominio
  src/style.css
  vite.config.js
  package.json
  package-lock.json
.github/workflows/
  ci-frontend.yml             # Build + artefacto frontend-build
  cd-frontend.yml             # Deploy manual a Cloudflare Pages (staging / production)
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

## Notas

- El repositorio usa **SHA-256** como formato de objetos. Los runners de GitHub inicializan git en SHA-1, por lo que el CI define `GIT_DEFAULT_HASH: sha256` para que `actions/checkout` pueda resolver el commit. Si el repo se migra a SHA-1, elimina esa variable.
- El badge del sitio muestra el ambiente (`local`, `staging` o `production`) detectado por el dominio; `VITE_APP_ENV` permite forzarlo en un build manual.
- El despliegue manual sin `run_id` toma la última ejecución exitosa de `ci-frontend.yml` en `main`.
- Los artefactos se retienen 7 días.
- `workflow_dispatch` solo aparece si el workflow existe en la rama por defecto del repositorio.
