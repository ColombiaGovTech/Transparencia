# ADR-0013: React, Tailwind y shadcn/ui en la interfaz, con los tokens de TRAZA

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #14 (portal de entidades), PR de la base de la interfaz
- **Complementa:** [ADR-0012](./0012-interfaz-unica-en-cloudflare-pages.md), sin reemplazar ninguna de sus decisiones

## Contexto

La interfaz de `frontend/` era una aplicación Vite en JavaScript plano, sin framework: cada página armaba su DOM con un constructor propio (`el()`), y la tabla, el detalle, la carga y el marco eran funciones imperativas. El issue #14 suponía ese enfoque y pedía un ADR si el equipo adoptaba un framework, porque las áreas del comerciante y del entregador heredan el marco.

Con cuatro áreas y una decena de pantallas por construir esta noche (portal de entidades, registro conversacional, observatorio y mapa operativo), el equipo necesitaba componentes reutilizables con estado, accesibilidad resuelta en diálogos y formularios, y una forma común de aplicar los tokens de los [lineamientos de diseño](../diseno/lineamientos.md). El dueño del producto decidió el 12 de diciembre de 2026, a las 21:43 (VB-1, opción A), pasar `frontend/` a React con Tailwind y shadcn/ui, con los tokens de TRAZA.

## Decisión

1. `frontend/` usa React 19.3.1 y React DOM 19.3.1, compilados con Vite 7 y `@vitejs/plugin-react` 5.2.0. Las versiones se fijan exactas en `package.json`.
2. Los estilos se escriben con Tailwind CSS 4.3.5 (`@tailwindcss/vite`). El tema se arma en `src/comun/estilos.css` a partir de `docs/diseno/tokens.css`, que sigue siendo la única fuente de los valores. El tema por defecto de Tailwind se vacía (`--color-*: initial`, `--font-*: initial`, radios y sombras): solo existen los colores, la letra (Ancízar Sans, servida desde `docs/diseno/fuentes/`), los radios y la sombra de TRAZA.
3. Los componentes base siguen el patrón de shadcn/ui (código copiado al repositorio, no una dependencia que dicte el aspecto), con `class-variance-authority` 0.7.1, `clsx` 2.1.1, `tailwind-merge` 3.7.3 y Radix (`@radix-ui/react-dialog` 1.3.4 y `@radix-ui/react-slot` 1.5.3). Viven en `src/comun/ui/`: botón, campo, tabla con detalle, diálogo, tarjetas de estado y el marco con la navegación por área. No se usa el aspecto por defecto de shadcn/ui.
4. Cada `src/AREA/area.js` solo describe el área (id, roles, páginas con `ruta`, `titulo`, `endpoint` y `roles` opcionales) y carga cada página con `cargar: () => import("./pagina.jsx")`. Así `npm run probar` sigue leyendo las áreas en Node, y el código de las áreas con sesión no viaja en la primera carga del observatorio.
5. La lógica de sesión, cliente de API, entorno y formato (`sesion.js`, `api.js`, `entorno.js`, `formato.js`) no cambia: es JavaScript sin React y la usan los componentes. La decisión de qué pantalla corresponde a una dirección vive en `src/comun/rutas.js`, sin React, con su prueba en `scripts/probar-base.mjs`.
6. El formulario de registro del comerciante sin JavaScript, que sirve la API (#13, [ADR-0001](./0001-topologia-y-lenguaje-de-la-api.md)), no cambia.

## Alternativas consideradas

- **Seguir sin framework:** sin dependencias nuevas y con el paquete más liviano, pero cada pantalla repetía el manejo de estado y la accesibilidad de diálogos y formularios. Se descartó por la decisión del dueño del producto.
- **Preact con capa de compatibilidad:** reduce el peso del motor de vistas a una fracción, pero Radix y los componentes de shadcn/ui se prueban sobre React y la compatibilidad agrega un punto de falla. Queda como palanca si el peso llega al límite.
- **shadcn/ui con su tema por defecto:** más rápido de montar, pero trae una paleta y una letra que los lineamientos prohíben. Se descartó: el tema se arma con los tokens de TRAZA.

## Consecuencias

### Positivas
- Componentes con estado, una sola implementación de tabla, detalle, campo y diálogo para las cuatro áreas, y foco y teclado resueltos por Radix en los diálogos.
- Los tokens de `docs/diseno/tokens.css` llegan a Tailwind sin copiarse: un cambio de valor se hace en un solo lugar.
- Cada página se carga aparte, lo que resuelve el riesgo que el ADR-0012 dejó abierto sobre el ADR-0009: el código del portal no viaja en la primera carga del observatorio.

### Negativas / Trade-offs
- El motor de React pesa. Medido el 2026-12-12 sobre `npm run build`, con gzip nivel 9 sobre los archivos que pide el navegador al abrir la portada pública: 121.484 bytes en total (HTML, JavaScript, CSS y la fuente de 26.744 bytes) y 90.022 bytes de JavaScript. Los límites son 150.000 bytes en la primera carga del observatorio (#20) y 130 KB de JavaScript (lineamientos, "Rendimiento en gama baja").
- El código de las áreas con sesión sigue siendo público, como ya advertía el ADR-0012: el paquete no lleva datos ni secretos y la protección está en la API.
- Cambiar de framework exige migrar las páginas que ya existían en las cuatro áreas; la base de este PR las migra.

### Riesgos o acciones de seguimiento
- El mapa (Leaflet) y las gráficas (Chartist) del ADR-0009 se montan dentro de componentes de React por referencia al nodo, sin envoltorios de terceros. Se verifica el peso de cada uno al agregarlo, y se cargan solo en la página que los usa.
- Cada PR de interfaz deja la medición de bytes con el mismo procedimiento; si la primera carga pasa de 140.000 bytes, se evalúa la alternativa de Preact antes de seguir agregando.
- El CI del frontend solo compila. Las pruebas de Node (`probar:sesion`, `probar:base` y las de cada área) deberían correr en el CI; ese cambio es del carril 2.
