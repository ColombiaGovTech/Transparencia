# Stack e infraestructura

Referencia rápida del stack y la infraestructura de TRAZA en `main` (commit `c8b98d2`, 13 de diciembre de 2026). El detalle de arquitectura está en [vista-general](./vista-general.md), el estado y los cambios de despliegue en [despliegue](./despliegue.md) y las decisiones en los ADR [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md), [0002](../adr/0002-postgresql-con-permisos-en-la-base.md), [0003](../adr/0003-configuracion-y-secretos.md) y [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md).

> Este documento separa **lo que existe hoy** de **el estado objetivo**. Lo que falta se marca como pendiente y enlaza al documento que lo decide.

## Resumen

| Capa | Stack | Dónde corre |
|---|---|---|
| Interfaz (UI): observatorio público y áreas de comerciante, entregador y entidad | Vite, React y Tailwind con componentes al estilo shadcn/ui ([ADR 0013](../adr/0013-react-tailwind-y-shadcn-en-la-interfaz.md)) | Cloudflare Pages |
| Formulario de registro sin JavaScript | HTML generado por la API | VPS, servido por la API (pendiente) |
| API | Python + FastAPI + Uvicorn, monolito modular de ocho módulos | VPS, systemd, `127.0.0.1` |
| Datos | JSON ficticios (hoy) o PostgreSQL + PostGIS con RLS (instalado en la VPS; carga de datos pendiente) | Repositorio / VPS |
| Entrada y TLS | Cloudflare (DNS, proxy, TLS y túnel) | Cloudflare |
| Proxy y despliegue | Nginx + systemd + venv por entorno | VPS Hetzner |
| CI/CD | GitHub Actions, artefactos, GitHub Environments y merge queue | GitHub |

## UI

### Interfaz en Cloudflare Pages

- Carpeta: `frontend/`. Una sola aplicación con el observatorio público y las áreas con sesión ([ADR 0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md)).
- Stack: **Vite `^7.2.2`**, React 19.3.1, Tailwind CSS 4.3.5 y componentes al estilo shadcn/ui sobre Radix, con el tema armado desde `docs/diseno/tokens.css` ([ADR 0013](../adr/0013-react-tailwind-y-shadcn-en-la-interfaz.md)). Cada página se carga aparte.
- Build: `npm ci && npm run build` (Node 24 en CI) → `frontend/dist/`.
- Entrega: `ci-frontend.yml` publica el artefacto `frontend-build`; `cd-frontend.yml` despliega con Wrangler en **Cloudflare Pages**.
- Ramas de Pages: `main` para production, `staging` para staging.
- Consumo de la API: `VITE_API_BASE_URL`, por defecto `https://api.arkoiot.com`.
- Hoy trae la página "Estado de la API" del observatorio, que muestra `greeting`, ambiente y `features` de la API, y una página inicial por área con sesión simulada y datos ficticios. El observatorio completo (mapas y gráficas) es el estado objetivo:
  - Mapas con Leaflet y zonas hexagonales, gráficas con Chartist ([ADR 0009](../adr/0009-mapas-y-graficas.md)).
  - GeoJSON de zonas en `frontend/src/zonas/`, importado con `?url`.
  - `frontend/public/_headers` para caché de `/assets/*`.
  - Actualización por cortes y caché de Cloudflare ([ADR 0010](../adr/0010-actualizacion-en-vivo.md)).

### Áreas con sesión

- Carpetas: `frontend/src/comerciante/`, `frontend/src/entregador/` y `frontend/src/entidad/`, con la base común en `frontend/src/comun/`. Cada área se registra con su `area.js`.
- Se publican en el mismo sitio de Pages que el observatorio y llaman a la API por la dirección absoluta de `VITE_API_BASE_URL`, con `credentials: "include"`.
- La API responde CORS con credenciales solo a los orígenes de `cors.allowedOrigins`; las rutas públicas se piden sin credenciales. En production la interfaz y la API son del mismo sitio (`arkoiot.com`); en staging no, y la cookie de sesión queda por resolver ([ADR 0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md)).
- El formulario de registro sin JavaScript lo genera la API en el servidor.

## Backend

### Stack y versiones

| Componente | Versión | Nota |
|---|---|---|
| Python | 3.14.4 en la VPS; 3.14 en CI | Requiere 3.11 o superior |
| FastAPI | `0.168.0` | `src/requirements.txt` |
| Uvicorn | `0.56.0` | Servidor ASGI |
| Pydantic | `2.14.4` | Validación |
| psycopg | `3.3.10` (`[binary,pool]`) | PostgreSQL |
| psycopg-pool | `3.3.4` | Pool |
| cryptography | `51.0.1` | Cifrado por campo y seudónimos |
| pytest | `9.2.0` | Solo desarrollo (`requirements-dev.txt`) |
| httpx | `0.29.0` | Pruebas HTTP |

### Estructura

- `src/app/nucleo/`: configuración validada, sesión de datos con claims, eventos, seudónimo, cifrado y migrador.
- `src/app/modulos/<modulo>/`: `contrato.py`, `rutas.py` y `migraciones/`.
- `src/app/datos_simulados/`: datos ficticios con el mismo esquema que las tablas.
- `src/db/migraciones/`: SQL base (roles, extensiones, RLS, auditoría).
- `src/tests/`: contrato, fronteras, esquema, RLS, eventos y HTTP.

Módulos, en el orden en que se aplican sus migraciones:

| Módulo | Prefijo HTTP | Responsabilidad |
|---|---|---|
| `identidad` | `/api/identidad` | Organizaciones, usuarios, roles, entregadores, beneficiarios, seudónimos |
| `registro` | `/api/registro` | Registro del comerciante y canales |
| `ingesta` | `/api/ingesta` | Importación de archivos |
| `conciliacion` | `/api/conciliacion` | Coincidencias exactas y difusas |
| `puntaje` | `/api/puntaje` | Recepción previa |
| `entregas` | `/api/entregas` | Jornadas, asignación y estados |
| `auditoria` | `/api/auditoria` | Bitácora encadenada |
| `observatorio` | `/api/observatorio` | Agregados por zona |

Endpoints actuales de demostración: `/api/health` y `/api/hello`. El resto de módulos ya expone sus routers, pero muchas funciones de contrato lanzan `NotImplementedError` hasta que su issue las implemente ([contratos](../desarrollo/contratos.md)).

### Datos y configuración

- `datos.backend` en `appsettings.json` elige `json` (por defecto) o `postgres`.
- JSON: `src/app/datos_simulados/*.json`; las escrituras viven en memoria salvo `datos.json_persistir`.
- PostgreSQL: PostGIS + RLS; los módulos usan el repositorio de `nucleo/datos/` y no abren conexiones.
- `appsettings.json` se genera en el CD desde `src/appsettings.example.json` + variables/secrets del GitHub Environment.
- La API relee el archivo si cambia su `mtime`; las claves obligatorias se validan al arrancar.
- Secrets: solo llaves y credenciales (por ejemplo `DATABASE_URL`) van como **secret**; lo demás va como variable.
- CORS: lo aplica `src/app/cors.py`; la interfaz (observatorio y áreas con sesión) solo puede leer desde los orígenes configurados en `cors.allowedOrigins`, y con credenciales.

### Desarrollo local

| Comando | Qué hace |
|---|---|
| `make instalar` | Crea `~/.venvs/traza` e instala `src/requirements-dev.txt` |
| `make dev` | API en `http://127.0.0.1:5001` con datos JSON |
| `make db-up` | PostgreSQL + PostGIS `17-3.6.1` en `127.0.0.1:54340` |
| `make migrar` | Migraciones del núcleo y los módulos |
| `make sembrar` | Carga los JSON simulados en PostgreSQL |
| `make test` | pytest; las pruebas de PostgreSQL se saltan sin base |
| `make datos-simulados` | Regenera los JSON ficticios |

## Infraestructura

### Cloudflare

| Pieza | Valor |
|---|---|
| DNS | Zona `arkoiot.com` |
| Pages (observatorio) | `transparencia-1ih.pages.dev` (production) y `staging.transparencia-1ih.pages.dev` (staging) |
| Host de la API | `api.arkoiot.com` |
| Alias de `server_name` | `hackathon.arkoiot.com` (hoy el DNS de ese host apunta a Pages, no a la API) |
| Entrada a la VPS | Cloudflare Tunnel (`cloudflared`) → `http://localhost:8000` |
| TLS | Terminado en Cloudflare; en la VPS Nginx aún escucha HTTP en `8000` |
| Firewall de origen | El puerto 8000 no es público; el túnel conecta hacia afuera |

### VPS

Datos observados el 12 de diciembre de 2026:

| Dato | Valor |
|---|---|
| Proveedor | Hetzner Cloud |
| Host | `116.203.114.120` |
| Sistema | Ubuntu 26.04.1 LTS |
| Arquitectura | `aarch64` |
| Memoria / disco | 3.8 GB / 38 GB |
| Proxy | Nginx 1.28.3, puerto `8000` |
| Túnel | `cloudflared` activo |
| Python | 3.14.4 |

Layout por entorno:

```text
/opt/transparencia-api-<env>/
  src/                 # código FastAPI
  venv/                # virtualenv con requirements.txt
  appsettings.json     # configuración del entorno (0600, dueño hackathon)
```

| Servicio | Unidad systemd | Puerto local | Upstream |
|---|---|---|---|
| API production | `transparencia-api-production` | `127.0.0.1:3001` | `uvicorn app.main:app` |
| API staging | `transparencia-api-staging` | `127.0.0.1:5001` | `uvicorn app.main:app` |

- Usuario de despliegue: `hackathon`.
- `root` solo se usa en el aprovisionamiento inicial.
- `hackathon` puede ejecutar únicamente `sudo /usr/local/sbin/transparencia-deploy`.
- La clave privada de despliegue no está en la VPS ni en el repositorio.

### Nginx y enrutamiento

Un solo sitio en `:8000` con `server_name api.arkoiot.com hackathon.arkoiot.com`:

```nginx
map $http_origin $transparencia_api_upstream {
    default                                       http://127.0.0.1:3001;
    "https://hackathon.arkoiot.com"               http://127.0.0.1:3001;
    "https://transparencia-1ih.pages.dev"         http://127.0.0.1:3001;
    "https://staging.transparencia-1ih.pages.dev" http://127.0.0.1:5001;
    "http://localhost:5173"                       http://127.0.0.1:3001;
}
```

- El `Origin` lo envía el navegador; clientes sin `Origin` van a production.
- El `Origin` es controlado por el cliente: esto separa entornos para la demo, **no es una barrera de seguridad**. El estado objetivo es un nombre de host por entorno ([despliegue](./despliegue.md#tls-de-origen-y-firewall)).
- Las APIs escuchan solo en `127.0.0.1`; Nginx escucha en `0.0.0.0:8000`, pero el firewall de Hetzner no publica ese puerto: solo el túnel lo alcanza desde `localhost`.

### PostgreSQL

- **Hoy:** PostgreSQL 18.7 + PostGIS 3.7 en la VPS, escuchando en `127.0.0.1:5432`; bases `traza_staging` y `traza_production`; roles compartidos sin login más roles con login por entorno; 17 migraciones aplicadas por base. Los datos cargados siguen siendo los JSON simulados: la carga CSV es otro issue.
- **Respaldos:** `cd-db.yml` hace un `pg_dump` con el rol de respaldo, verifica con `pg_restore --list`, restaura en una base temporal, cifra con `age` y publica el respaldo fuera de la VPS. La tarea diaria programada sigue pendiente.
- **Scripts:** instalación, roles y aprovisionamiento en [`deploy/postgres/`](../../deploy/postgres/README.md).
- **Objetivo:** PostgreSQL + PostGIS en la VPS, sin puerto público, una base por entorno, RLS forzado, roles separados y migraciones solo hacia adelante ([ADR 0002](../adr/0002-postgresql-con-permisos-en-la-base.md)).

### GitHub Actions

| Workflow | Se dispara con | Qué hace |
|---|---|---|
| `ci-frontend.yml` | push/PR a `main`, cambios en `frontend/**` | `npm ci`, build de Vite y artefacto `frontend-build` |
| `cd-frontend.yml` | `workflow_dispatch` (staging/production) | Descarga el build y publica en Cloudflare Pages |
| `ci-api.yml` | push/PR/merge_group a `main` | Python 3.14, PostGIS, pruebas, `ruff`, `mypy`, `pip-audit`, `gitleaks` y artefacto `api-source` |
| `cd-api.yml` | `workflow_run` del CI y `workflow_dispatch` | Staging automático; production manual con aprobación; genera `appsettings.json`, sube fuente, crea/actualiza el venv y verifica `/api/health` |
| `ci-db.yml` | push/PR/merge_group con cambios de esquema o migraciones | PostGIS, dueño de migraciones NOSUPERUSER, migraciones y pruebas de RLS |
| `cd-db.yml` | `workflow_dispatch` (staging/production) | Artefacto de `ci-api.yml` en `main`; respaldo cifrado, restauración de prueba y migraciones sin tocar el código en ejecución |

- Artefactos: 7 días.
- `GIT_DEFAULT_HASH: sha256` porque el repositorio es SHA-256.
- Los tres CI usan el runner group `Default` con labels `self-hosted, Windows, X64`. El runner debe tener **Docker Desktop con contenedores Linux** para el PostGIS de `ci-api` y `ci-db`; el servicio se publica en `127.0.0.1:55432` y se retira al terminar el job.
- `scripts/preparar_postgres_ci.py` crea los roles y la base del CI sin depender de `bash` ni de `psql`, para que funcione en Windows.
- Entornos de GitHub: `staging` y `production`, con variables y secrets propios.
- Variables de entorno: `CORS_ALLOWED_ORIGINS`, `NGINX_SERVER_NAME`, `NGINX_LISTEN_PORT`, `GREETING`, `FEATURES__DEBUG`, `APPNAME`, entre otras.
- Secrets: `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`, `VPS_KNOWN_HOSTS`, `DATABASE_URL`, `TRAZA_ADMIN_DATABASE_URL`, `TRAZA_RESPALDO_DATABASE_URL`, `TRAZA_RESPALDO_PUBLICA`, `TRAZA_RESPALDO_PRIVADA` y, si se usa, `TRAZA_RESPALDO_DESTINO` (según el entorno).
- `main` exige PR y usa **merge queue**; las ramas se borran al fusionar.
- Staging de la API es automático al terminar el CI; production es manual y exige aprobación del Environment ([despliegue](./despliegue.md#ramas-entornos-y-aprobaciones)).

## Flujo de una petición

```mermaid
flowchart LR
  UI["Interfaz: observatorio y áreas con sesión<br/>Vite · Cloudflare Pages"]
  CF["Cloudflare<br/>DNS · TLS · Tunnel"]
  NGX["Nginx :8000<br/>Origin map"]
  PROD["FastAPI production<br/>127.0.0.1:3001"]
  STG["FastAPI staging<br/>127.0.0.1:5001"]
  DB[("PostgreSQL 18 + PostGIS 3.7<br/>VPS, sin puerto público")]

  UI -->|"HTTPS api.arkoiot.com"| CF
  CF -->|"túnel"| NGX
  NGX -->|"Origin staging"| STG
  NGX -->|"resto / sin Origin"| PROD
  PROD -.-> DB
  STG -.-> DB
```

## Pendientes para completar la infraestructura

| Pendiente | Documento |
|---|---|
| Dominio propio de staging bajo `arkoiot.com` o una sesión que no dependa de cookies entre sitios | [ADR 0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md) |
| Respaldo diario cifrado, restauración de prueba y separación estricta de credenciales por entorno | [despliegue](./despliegue.md#postgresql) · [deploy/postgres](../../deploy/postgres/README.md) |
| Nginx en `443` con certificado de origen y Cloudflare Full (strict) | [despliegue](./despliegue.md#tls-de-origen-y-firewall) |
| Firewall restringido a rangos de Cloudflare y cierre del 8000 | [despliegue](./despliegue.md#tls-de-origen-y-firewall) |
| Proceso trabajador en una segunda unidad systemd | [vista-general](./vista-general.md) |
| Regla de caché del corte público en Cloudflare | [despliegue](./despliegue.md#regla-de-caché-del-corte-público) |
| Staging automático y production con aprobación | [despliegue](./despliegue.md#ramas-entornos-y-aprobaciones) |
| Observatorio completo: Leaflet, Chartist, GeoJSON y `_headers` | [ADR 0009](../adr/0009-mapas-y-graficas.md) |

## Referencias

- [Vista general de la arquitectura](./vista-general.md)
- [Despliegue](./despliegue.md)
- [Modelo de dominio](./modelo-de-dominio.md)
- [Seguridad y privacidad](./seguridad-y-privacidad.md)
- [Módulos y contratos](../desarrollo/contratos.md)
- [Reglas del producto](../producto/reglas.md)
- [README del repositorio](../../README.md)
