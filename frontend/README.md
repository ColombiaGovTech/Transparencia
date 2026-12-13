# Interfaz de TRAZA

Toda la interfaz vive aquí: el observatorio público y las áreas de comerciante, entregador y entidad. Es una aplicación Vite con React, Tailwind y componentes al estilo shadcn/ui ([ADR 0013](../docs/adr/0013-react-tailwind-y-shadcn-en-la-interfaz.md)), publicada en Cloudflare Pages ([ADR 0012](../docs/adr/0012-interfaz-unica-en-cloudflare-pages.md)). Llama a la API por la dirección absoluta `VITE_API_BASE_URL`, con CORS y credenciales. Hoy trabaja con la sesión simulada y datos ficticios.

## Correrla con la API local

Desde la raíz del repositorio, en una terminal, la API con datos simulados:

```bash
make dev                  # http://127.0.0.1:5001
```

La API debe aceptar el origen de la interfaz. El `appsettings.example.json` ya trae `http://localhost:5173` en `cors.allowedOrigins`. En otra terminal, la interfaz:

```bash
cd frontend
cp .env.example .env.local        # y cambia VITE_API_BASE_URL a http://localhost:5001
npm install
npm run dev                       # http://localhost:5173
```

Sin API, `npm run probar:base` prueba el enrutador y la descripción de las áreas, y `npm run probar:sesion` el cliente de sesión. Con las dos corriendo, `npm run probar` llama a la API como lo haría el navegador desde otro sitio: comprueba el preflight de CORS, la ruta de cada área con cada persona ficticia, el 401 sin sesión y que las personas coincidan con la semilla. Otra API u otro origen: `API_URL=http://127.0.0.1:5001 ORIGEN=http://localhost:5173 npm run probar`.

## Salida de la compilación

```bash
npm run build             # genera frontend/dist/
```

Pages publica `frontend/dist/`. El entorno se detecta por el nombre del sitio (`localhost` es local, `staging.` es staging, lo demás es production) y `VITE_APP_ENV` lo fuerza. Sin fuentes ni imágenes externas.

## Dónde escribe cada carril

| Carpeta | Carril | Contenido |
|---|---|---|
| `src/comun/` | 1 | Cliente de API, sesión, enrutador (`rutas.js`), marco, entrada, formato, tema (`estilos.css`) y componentes base (`ui/`) |
| `src/observatorio/` | 4 | Páginas públicas: solo cortes agregados, sin sesión ni credenciales |
| `src/comerciante/` | 3 | Páginas del comerciante |
| `src/entregador/` | 3 | Páginas del entregador |
| `src/entidad/` | 4 | Páginas de la entidad (analista y administrador) |

Un área no importa archivos de otra área. Lo que dos áreas necesiten va en `src/comun/` y se pide al carril 1. `src/main.js` descubre solo las carpetas que tengan un `area.js`.

## Sesión simulada

Todo lo que sabe de autenticación vive en `src/comun/sesion.js`. La persona escoge un usuario ficticio de la semilla y el cliente envía sus cabeceras `X-Traza-Usuario`, `X-Traza-Organizacion` y `X-Traza-Rol` en cada llamada privada ([tabla de personas](../README.md#sesión-simulada)). Cada pantalla lleva el rótulo "Sesión simulada, datos ficticios" en la franja negra.

Las áreas solo usan `usarConsulta` (o `obtener(ruta)` de `src/comun/api.js`) y `sesionActual()`. La entrada (`src/comun/entrada.jsx`) ofrece el ingreso real con correo y contraseña (issue #12) y, fuera de production, las personas ficticias. Si la API responde 401, la interfaz cierra la sesión y vuelve a la entrada; una caída de red no cierra nada. Mientras sea simulada, la sesión vive en `sessionStorage`: sobrevive a F5 y se pierde al cerrar la pestaña.

`obtener` envía `credentials: "include"` y las cabeceras de la sesión. La API responde CORS con credenciales solo a los orígenes de `cors.allowedOrigins` (variable `CORS_ALLOWED_ORIGINS` de cada Environment). Una página pública pasa `publico: true` y la llamada no lleva credenciales ni cabeceras de sesión.

El enrutador muestra a cada rol solo las áreas que le corresponden. Eso es una comodidad: lo que protege el dato es la API y las políticas de la base.

## Tema y componentes

El tema sale de `../docs/diseno/tokens.css`, la única fuente de los valores: `src/comun/estilos.css` los nombra para Tailwind y vacía el tema por defecto, así que solo existen los colores de TRAZA (`bg-marca`, `text-tinta`, `border-regla`, `bg-hundido`, `text-alarma`…), la letra Ancízar Sans, los radios (`rounded-campo`, `rounded-chip`, `rounded-panel`, `rounded-pildora`) y la sombra del panel público. Un color nuevo exige token, cálculo de contraste y la tabla de los lineamientos.

Componentes base en `src/comun/ui/`, al estilo de shadcn/ui (el código vive aquí; no se usa su aspecto por defecto):

| Componente | Archivo | Para qué |
|---|---|---|
| `Boton` | `boton.jsx` | Variantes `principal`, `secundario`, `alarma`, `franja` y `texto`; `enviando` evita el doble envío; `asChild` para enlaces |
| `Campo`, `Entrada`, `Seleccion` | `campo.jsx` | Etiqueta persistente, ayuda y error enlazados con `aria-describedby`, 44 px de alto |
| `TablaDeDatos`, `DetalleDeRegistro` | `tabla.jsx` | Tabla de una ruta de lectura con carga, error, vacío, orden, total, procedencia y el detalle con todos los campos |
| `Dialogo`, `ContenidoDeDialogo` | `dialogo.jsx` | Diálogo de Radix: atrapa el foco, Esc lo cierra y el foco vuelve al control que lo abrió |
| `Cargando`, `Vacio`, `ErrorDeCarga`, `Aviso`, `Procedencia` | `estado.jsx` | Estados de una consulta; sin conexión dice "No pudimos conectar con el servidor. Intente de nuevo." |
| `Marco` | `../marco.jsx` | Franja, navegación por área en menú plegable (cajón en celular) y contenido |

`usarConsulta(ruta, { publico })` (`src/comun/usar-consulta.js`) consulta la API desde un componente, cancela al cambiar de pantalla y conserva los datos mientras recarga.

## Agregar una página a un área

1. Crea `src/AREA/mi-pagina.jsx` con un componente por omisión. Para una tabla basta esto:

   ```jsx
   import { TablaDeDatos } from "../comun/ui/tabla.jsx";

   export default function Jornadas() {
     return (
       <TablaDeDatos
         titulo="Jornadas"
         singular="Jornada"
         endpoint="/api/entregas/jornadas"
         columnas={[
           { clave: "nombre", titulo: "Nombre", tipo: "texto" },
           { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
         ]}
         vacio="Todavía no hay registros en esta área."
       />
     );
   }
   ```

2. Descríbela en `paginas` de `src/AREA/area.js`: `{ ruta: "jornadas", titulo: "Jornadas", endpoint: "/api/entregas/jornadas", cargar: () => import("./jornadas.jsx") }`. Con `roles: [...]` la página queda solo para esos roles dentro del área: el menú no la ofrece a los demás y la dirección directa responde "Acceso denegado". `area.js` no importa componentes de forma estática: `npm run probar` lo lee en Node y la página se carga aparte.

Los tipos de columna son `texto`, `fecha`, `fechahora`, `entero`, `decimal`, `pesos`, `proporcion` y `codigo`; `ancho: true` oculta la columna en celular. Para un área nueva, crea la carpeta con su `area.js` (`id`, `titulo`, `roles`, `paginas`; `publica: true` si se ve sin sesión).

`npm run probar` toma el `endpoint` de cada página privada, así que una página nueva queda probada sin tocar el script.

## Peso del paquete

Cada PR de interfaz mide la primera carga de la portada pública sobre `npm run build`, con gzip nivel 9 sobre los archivos que pide el navegador. Límites: 150.000 bytes en la primera carga del observatorio (#20) y 130 KB de JavaScript (lineamientos). Medición de la base, 2026-12-12: 121.484 bytes en total, 90.022 de JavaScript.

## Reglas de esta interfaz

- Todo texto que llega de la API se pinta como texto de React; nunca con `dangerouslySetInnerHTML`.
- Las cifras y fechas salen de `src/comun/formato.js`: miles con punto, decimales con coma, fechas `dd/mm/aaaa` y horas de 24 horas en Bogotá.
- Una celda o un campo vacío dice "sin dato". Cada tabla lleva su fuente y la hora de la consulta.
- No hay botón "Borrar": los registros se anulan con motivo (regla 2 de `AGENTS.md`).
- Ningún dato personal va en el bundle estático: todo llega de la API en tiempo de ejecución.
- Solo datos ficticios. Ningún secreto ni llave en este directorio; `VITE_API_BASE_URL` es una dirección pública, no un secreto.
