# ADR-0012: Interfaz única en Cloudflare Pages que consume la API con CORS y credenciales

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #28 y #30
- **Reemplaza en parte:** [ADR-0001](./0001-topologia-y-lenguaje-de-la-api.md), la decisión 2 (interfaz privada servida por Nginx bajo el dominio de la API)

## Contexto

El ADR 0001 separó dos piezas: el observatorio público en Cloudflare Pages y la interfaz privada en la VPS, servida por Nginx en el mismo dominio que la API para que las cookies de sesión fueran del mismo origen. El PR #28 construyó esa interfaz en `frontend-privado/` y el PR #30 la revirtió. Su código sigue en el historial.

El equipo decidió que toda la interfaz va en `frontend/`, con la estructura Vite que ya existe, publicada en Cloudflare Pages, y que consume la API por la dirección absoluta que fija `VITE_API_BASE_URL`. En production la API está en `https://api.arkoiot.com` y la interfaz en `https://hackathon.arkoiot.com`. En staging la interfaz está en `https://staging.transparencia-1ih.pages.dev`. Los orígenes que la API acepta están en la variable `CORS_ALLOWED_ORIGINS` de cada Environment.

Sobre las cookies, una cookie `SameSite` solo viaja entre dos hosts del mismo sitio, y el sitio es el dominio registrable: la entrada de la Public Suffix List más la etiqueta anterior ([MDN](https://developer.mozilla.org/en-US/docs/Glossary/Site)). La lista, consultada el 2026-12-12, incluye `pages.dev` y no incluye `arkoiot.com` ([lista](https://publicsuffix.org/list/public_suffix_list.dat)). Por eso `hackathon.arkoiot.com` y `api.arkoiot.com` son del mismo sitio, y `staging.transparencia-1ih.pages.dev` pertenece al sitio `transparencia-1ih.pages.dev`, distinto del de la API. Una cookie enviada entre sitios necesita `SameSite=None; Secure` ([MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Cookies)), y Safari ya bloquea casi todas las cookies de terceros ([WebKit](https://webkit.org/blog/10218/full-third-party-cookie-blocking-and-more/)).

## Decisión

1. Hay una sola interfaz, en `frontend/`, publicada en Cloudflare Pages. Reúne el observatorio público (`src/observatorio/`) y las áreas de comerciante, entregador y entidad (`src/comerciante/`, `src/entregador/`, `src/entidad/`), con una base común en `src/comun/`. Cada área se registra con su `area.js`.
2. La interfaz llama a la API con la dirección absoluta de `VITE_API_BASE_URL`. Las llamadas privadas envían `credentials: "include"` y las cabeceras `X-Traza-*` de la sesión simulada; las del observatorio no envían credenciales ni cabeceras de sesión.
3. La API responde CORS con credenciales solo a los orígenes de `CORS_ALLOWED_ORIGINS`, con el origen exacto en `Access-Control-Allow-Origin` y `Access-Control-Allow-Credentials: true`. Con el comodín `*` el navegador rechaza una llamada con credenciales ([MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS)), de modo que cada Environment lista los orígenes de su interfaz.
4. Ningún dato personal va en el paquete estático. Las vistas privadas piden todo a la API en tiempo de ejecución y la API exige sesión: sin ella responde 401.
5. Este ADR reemplaza la decisión 2 del ADR 0001. Las demás decisiones del ADR 0001 siguen vigentes, incluida la del formulario de registro sin JavaScript que sirve la API.

## Alternativas consideradas

- **Interfaz privada en la VPS con Nginx (ADR 0001):** conserva el mismo origen y no necesita CORS con credenciales. Se descartó por la decisión del equipo de publicar toda la interfaz desde `frontend/` en Pages.
- **Dos aplicaciones en Pages, una pública y una privada:** separa el código que ve cualquiera del código con sesión, pero duplica el build, la publicación y la base común. Se descartó: la decisión del equipo es una sola aplicación.

## Consecuencias

### Positivas
- Un solo proyecto, un solo build y un solo pipeline de publicación para toda la interfaz.
- En production la interfaz y la API son del mismo sitio (`arkoiot.com`), así que la cookie de sesión del issue #12 puede ser `SameSite=Lax`, sin `SameSite=None` ni cookies de terceros.
- La VPS deja de servir archivos de la interfaz: Nginx solo reenvía a la API.

### Negativas / Trade-offs
- Las llamadas privadas entre orígenes llevan cabeceras propias (`X-Traza-*`), así que el navegador envía antes un preflight `OPTIONS`; la API lo responde con `Access-Control-Max-Age: 86400` (`src/app/cors.py`).
- El código de las vistas privadas viaja en el mismo paquete que el observatorio, así que lo descarga cualquiera que abra el sitio. Por eso el paquete no lleva datos ni secretos, y la protección está en la API y en las políticas de la base.
- Ya no se cumple la frase del ADR 0001 sobre sesiones del mismo origen y sin CORS con credenciales. Las rutas privadas responden CORS con credenciales a los orígenes permitidos.

### Riesgos o acciones de seguimiento
- En staging, `pages.dev` es otro sitio que `arkoiot.com`: la cookie de sesión necesitaría `SameSite=None; Secure` y Safari la bloquea. Staging debe tener un dominio propio bajo `arkoiot.com` para la interfaz y para la API, o usar otra estrategia de sesión que no dependa de cookies entre sitios. Se resuelve en los issues #11 y #12; la sesión simulada con cabeceras `X-Traza-*` no usa cookies y este problema no la afecta.
- En production, `SameSite=Lax` basta porque los dos hosts son del mismo sitio. `Domain=arkoiot.com` solo se justifica si otro host del sitio además de la API debe recibir la cookie, y la haría llegar a todos los subdominios de `arkoiot.com`. Si solo la API la recibe, puede ser exclusiva del host (`__Host-`, sin `Domain`). Se decide en el issue #12.
- Con cookies y orígenes hermanos, las rutas que cambian datos necesitan una defensa explícita (cabecera propia o token); se define en el issue #12.
- El mapa operativo del ADR 0010 recibe eventos por `EventSource`, que entre orígenes necesita la opción `withCredentials` y una respuesta con CORS con credenciales ([MDN](https://developer.mozilla.org/en-US/docs/Web/API/EventSource/EventSource)). El ADR 0010 y el ADR 0004 hablan de la plataforma privada y del mismo origen; lo que digan sobre dónde se sirve la interfaz queda sustituido por este ADR.
- Las direcciones de cada despliegue de Pages son otros orígenes y no figuran en `CORS_ALLOWED_ORIGINS`: no pueden llamar a la API con credenciales.
- El ADR 0009 dice que el paquete público no incluye el código de la capa operativa del mapa. Con una sola interfaz eso se cumple si cada área con sesión se carga por separado con importación dinámica; de lo contrario el código viaja con el observatorio. Se resuelve antes de agregar esa capa.
