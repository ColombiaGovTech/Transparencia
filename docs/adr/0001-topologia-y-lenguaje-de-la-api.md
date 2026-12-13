# ADR-0001: Topología híbrida por sensibilidad del dato y API en Python

- **Estado:** Aceptado, reemplazado en parte por [0012](./0012-interfaz-unica-en-cloudflare-pages.md)
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

TRAZA exige que nada público sea personal (regla 4), que cada actor vea solo lo suyo mediante sesiones (regla 5) y que el comerciante y el entregador puedan usar celulares de gama baja con conexión lenta.

Las sesiones tienen una razón técnica: si la interfaz y la API viven en sitios distintos, la cookie es de terceros, Firefox y Safari la restringen por defecto y para enviarla entre sitios necesita `SameSite=None; Secure` ([MDN](https://developer.mozilla.org/en-US/docs/Web/Privacy/Guides/Third-party_cookies)).

La API que hay hoy en `main` es una aplicación FastAPI de demostración (PR #8, commit 0273438) que solo expone `/api/health` y `/api/hello`; `src/requirements.txt` fija `fastapi==0.168.0` y `uvicorn==0.56.0`. Lo que TRAZA agrega es procesamiento de datos: archivos CSV y XLSX de formato libre, extracción con modelos de lenguaje, comparación difusa y puntaje probabilístico. DELM, la librería de extracción que menciona la propuesta, es de Python: valida la salida contra un esquema, admite un límite de presupuesto y reanuda ejecuciones interrumpidas ([documentación](https://center-for-applied-ai.github.io/delm)).

## Decisión

1. El observatorio público es una aplicación estática en Cloudflare Pages: solo agregados, sin sesión, y consulta la API con GET sin credenciales.
2. La plataforma privada va en la VPS bajo un solo dominio. Nginx sirve la interfaz privada (Vite) y reenvía `/api` a la API, para que las cookies sean del mismo origen.
3. El formulario de registro funciona sin JavaScript y lo sirve la API como HTML ([plantillas](https://fastapi.tiangolo.com/advanced/templates/) y [formularios](https://fastapi.tiangolo.com/tutorial/request-forms/) de FastAPI), para celulares de gama baja.
4. La API es un monolito modular con ocho módulos: identidad y acceso, registro y canales, ingesta, conciliación, puntaje, jornadas y entregas, auditoría y observatorio. Se hablan por funciones y eventos internos, no por HTTP. Un proceso trabajador con el mismo código atiende las importaciones grandes.
5. La API usa Python con FastAPI y Pydantic, y psycopg 3 con SQL explícito. La extracción usa DELM, la lectura de XLSX openpyxl y la comparación difusa rapidfuzz.
6. Se construye sobre la API FastAPI que ya está en `main`. Se conservan sus pipelines (`ci-api.yml`, `cd-api.yml`, `bootstrap-vps.sh` y `transparencia-deploy.sh`), los de Pages y la configuración con `appsettings.json`, y se amplían para PostgreSQL, el proceso trabajador y la interfaz privada ([despliegue](../arquitectura/despliegue.md)).

## Alternativas consideradas

- **Interfaz completa en Pages y API en otro dominio:** las sesiones cruzarían dos sitios, con cookies de terceros y CORS con credenciales.
- **Interfaz y API en Node.js (Next.js), todo en la VPS:** mezcla lo público y lo personal en un mismo despliegue, deja sin uso el pipeline de Pages y deja las tareas de datos sin DELM.
- **API en Node.js con un trabajador en Python:** permite usar DELM, pero obliga a mantener dos lenguajes y reparte la conciliación y el puntaje entre ambos.

## Consecuencias

### Positivas
- La regla 4 se cumple por construcción: el observatorio nunca recibe un dato personal.
- Las sesiones son del mismo origen, sin CORS con credenciales.
- Un solo lenguaje cubre la lógica de dominio y el procesamiento de datos.

### Negativas / Trade-offs
- `ci-api.yml`, `cd-api.yml`, `bootstrap-vps.sh` y `transparencia-deploy.sh` hoy solo despliegan la API de demostración y se amplían: base de datos, proceso trabajador, interfaz privada, TLS de origen y las pruebas de cada ADR.
- Hay dos despliegues que mantener (Pages y VPS), y Nginx sirve además la interfaz privada.
- Los límites entre módulos dependen de una prueba en CI que falle si un módulo importa los internos de otro.

### Riesgos o acciones de seguimiento
- `main` ya fija `fastapi` 0.168.0 y `uvicorn` 0.56.0. Las demás librerías se fijan en el primer issue que las use, después de verificarlas. Licencias según los metadatos de PyPI del 2026-12-12: FastAPI, Pydantic, rapidfuzz, openpyxl y DELM, MIT; uvicorn, BSD-3-Clause; psycopg, LGPL-3.0, que se usa como dependencia sin modificarla.
- FastAPI y rapidfuzz exigen Python 3.11 o superior (PyPI, 2026-12-12). El CI de `main` prueba con Python 3.13 y el entorno virtual de la VPS usa el `python3` del sistema, cuya versión no está registrada en el repositorio: el primer issue de la API fija la misma versión en ambos.
- Nginx no quita el prefijo `/api`: las rutas de la API ya lo llevan (`src/app/main.py`), así que FastAPI no necesita `root_path`. Si algún día lo quita, hay que configurarlo y confiar en las cabeceras del proxy ([documentación](https://fastapi.tiangolo.com/advanced/behind-a-proxy/)).
- Cloudflare recomienda iniciar los sitios estáticos nuevos en Workers y mantiene Pages ([documentación](https://developers.cloudflare.com/pages/)). Se conserva Pages porque su pipeline ya existe; conviene revisar su soporte.
