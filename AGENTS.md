# TRAZA · instrucciones para agentes y personas

TRAZA coordina, ejecuta y verifica entregas de apoyo a comerciantes afectados por el sismo en Cali, Pereira y Manizales. Antes de escribir código, lee [docs/README.md](./docs/README.md), las [ocho reglas](./docs/producto/reglas.md) y los ADR que toca tu issue.

## Arquitectura en una línea

Monolito modular en FastAPI con PostgreSQL y PostGIS en la VPS; toda la interfaz (observatorio y áreas con sesión) estática en Cloudflare Pages, que llama a la API con CORS y credenciales ([ADR 0001](./docs/adr/0001-topologia-y-lenguaje-de-la-api.md), [ADR 0002](./docs/adr/0002-postgresql-con-permisos-en-la-base.md), [ADR 0012](./docs/adr/0012-interfaz-unica-en-cloudflare-pages.md)).

| Carpeta | Contenido | Quién escribe |
|---|---|---|
| `src/app/nucleo/` | Conexión, transacción con claims, eventos internos, seudónimo, cifrado, configuración | Carril 1 |
| `src/app/modulos/<modulo>/` | `contrato.py` (funciones públicas), `rutas.py`, `migraciones/` | El carril dueño del módulo |
| `db/migraciones/` | SQL base: roles, extensiones, trigger anti-borrado | Carril 1 |
| `frontend/` | Interfaz única (Vite, Cloudflare Pages, [ADR 0012](./docs/adr/0012-interfaz-unica-en-cloudflare-pages.md)): raíz, configuración y `scripts/` | Carril 1 |
| `frontend/src/comun/` | Cliente de API, sesión simulada, enrutador, tabla, detalle y formato | Carril 1 |
| `frontend/src/observatorio/`, `frontend/src/entidad/` | Observatorio público y área de la entidad | Carril 4 |
| `frontend/src/comerciante/`, `frontend/src/entregador/` | Áreas del comerciante y del entregador | Carril 3 |
| `.github/workflows/`, `deploy/` | CI, CD y aprovisionamiento | Carril 2 |

## Datos: PostgreSQL en staging y production, JSON para pruebas y local

La base de PostgreSQL con PostGIS está montada en la VPS. Staging y production se despliegan con `datos.backend` en `postgres`; el backend `json` queda para las pruebas y para desarrollo local sin base, y el stack `docker-compose.local.yml` usa PostgreSQL por defecto. La fuente se elige con `datos.backend` en `appsettings.json` (`json` o `postgres`). Los módulos nunca leen archivos ni abren conexiones: usan el repositorio que entrega `nucleo/datos/`, que aplica las mismas reglas en los dos casos (filtro por organización, nada se borra, auditoría encadenada). El esquema de los JSON es el mismo de las tablas, así que la semilla ficticia se carga a PostgreSQL con `python -m app.nucleo.datos.semilla` (`cd-db.yml` lo hace en cada migración). Toda prueba de contrato corre contra los dos backends; las de PostgreSQL se saltan si no hay base disponible.

## Carriles

| Carril | Módulos | Issues |
|---|---|---|
| 1 · Núcleo e integración | nucleo, identidad, auditoria | 03 y esqueleto |
| 2 · Infraestructura | workflows, deploy | 01, 02, 04 |
| 3 · Comerciante y entrega | registro, entregas | 05, 06, 07, 12, 13, 15 |
| 4 · Entidad, datos y observatorio | ingesta, conciliacion, puntaje, observatorio | 08, 09, 10, 11, 14, 16 |

## Reglas que no se negocian

1. Un módulo no importa los internos de otro: usa su `contrato.py` o `nucleo`. Un cambio de contrato lo pide el carril interesado en el issue #12 y lo hace el carril 1. Una prueba de CI lo verifica.
2. Nada se borra. Los registros se anulan con `anulado_en`, `anulado_por` y `anulado_motivo`. Ninguna migración contiene DELETE, TRUNCATE ni DROP sobre tablas o columnas con datos; las migraciones solo avanzan.
3. Los permisos viven en la base: RLS forzado en toda tabla nueva, con su política y su prueba que intenta romperla. La aplicación nunca se conecta con un rol que salte las políticas.
4. Nada público es personal. El observatorio solo lee cortes agregados con k mayor o igual a 5.
5. La IA propone y una persona confirma. Ningún modelo recibe documento, nombre ni teléfono.
6. Solo datos ficticios; la interfaz no los rotula en pantalla. Ningún secreto en el repositorio, en registros ni en mensajes de commit; toda llave va como secret del Environment ([ADR 0003](./docs/adr/0003-configuracion-y-secretos.md)).
7. Este repositorio es público.

## Cómo se trabaja

- Flujo SDD: spec como GitHub Issue (`spec-generator`), ADR si cambia una decisión (`adr-generator`), plan y tareas en el issue (`issue-planner`), luego código. Ver [CONTRIBUTING.md](./CONTRIBUTING.md).
- Una rama por issue, desde `main` actualizado, con el formato de `CONTRIBUTING.md`. PR pequeños con `Closes #N`; rebase sobre `main` antes de abrirlos.
- Nadie hace push directo a `main`. El CI no corre en las ramas de PR: corre en la cola de merge y en `main`. Un PR se fusiona con CI en verde en la cola, revisión de un agente de revisión y sin tocar carpetas de otro carril. El agente corre las pruebas en local antes de encolarlo.
- Cada merge a `main` despliega a staging. Production se despliega a mano y con aprobación explícita.
- Con Claude Code: un workflow por carril, un agente por issue en su propio worktree; un modelo escribe y otro revisa.

## Comandos

Desarrollo local (base de datos en Docker, migraciones, datos ficticios y pruebas): ver la sección "Desarrollo local" del [README](./README.md).

## Antes de abrir un PR

- Pruebas en verde, incluidas las de políticas RLS y la de fronteras entre módulos.
- `gitleaks` sin hallazgos.
- Si el cambio afecta stack, infraestructura, modelo de datos o un contrato, el ADR o el documento de `docs/` correspondiente va en el mismo PR.
