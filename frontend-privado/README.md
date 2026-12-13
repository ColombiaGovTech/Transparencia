# Interfaz privada de TRAZA

Interfaz de comerciante, entregador y entidad. Es una aplicación Vite en JavaScript plano, sin framework. En la VPS la sirve Nginx bajo el mismo dominio que `/api`, así las cookies de sesión son del mismo origen ([ADR 0001](../docs/adr/0001-topologia-y-lenguaje-de-la-api.md)). Hoy trabaja con la sesión simulada y datos ficticios.

## Correrla con la API local

Desde la raíz del repositorio, en una terminal, la API con datos simulados:

```bash
make dev                  # http://127.0.0.1:5001
```

En otra terminal, la interfaz:

```bash
cd frontend-privado
npm install
API_DEV_URL=http://127.0.0.1:5001 npm run dev    # http://localhost:5173
```

El servidor de desarrollo reenvía `/api` a `API_DEV_URL` (por defecto `http://127.0.0.1:8000`, el puerto de `uvicorn app.main:app` sin opciones). Con las dos corriendo, `npm run probar` llama a la ruta de cada área con cada persona ficticia, comprueba que sin sesión la API responde 401 y compara las personas con la semilla.

## Salida de la compilación

```bash
npm run build             # genera frontend-privado/dist/
```

El carril 2 hace que el CD copie `frontend-privado/dist/` a la VPS (issue #22); este directorio no toca los workflows ni `deploy/`. Peso del primer build, medido el 2026-12-12: 25,1 kB sin comprimir y 9,7 kB con gzip (HTML, CSS y un solo archivo de JavaScript). Sin fuentes ni imágenes externas.

## Dónde escribe cada carril

| Carpeta | Carril | Contenido |
|---|---|---|
| `src/comun/` | 1 | Cliente de API, sesión, enrutador, tabla, detalle, formato y estilos |
| `src/comerciante/` | 3 | Páginas del comerciante |
| `src/entregador/` | 3 | Páginas del entregador |
| `src/entidad/` | 4 | Páginas de la entidad (analista y administrador) |

Un área no importa archivos de otra área. Lo que dos áreas necesiten va en `src/comun/` y se pide al carril 1. `src/main.js` descubre solo las carpetas que tengan un `area.js`.

## Sesión simulada

Todo lo que sabe de autenticación vive en `src/comun/sesion.js`. La persona escoge un usuario ficticio de la semilla y el cliente envía sus cabeceras `X-Traza-Usuario`, `X-Traza-Organizacion` y `X-Traza-Rol` en cada llamada ([tabla de personas](../README.md#sesión-simulada)). Cada pantalla lleva el rótulo "Sesión simulada, datos ficticios" en la franja negra.

Las áreas solo usan `obtener(ruta)` de `src/comun/api.js` y `sesionActual()`. Cuando el issue #12 traiga el inicio de sesión real, reemplaza `sesion.js`, `personas-ficticias.js` y `vista-entrada.js`, y las áreas no cambian. Si la API responde 401, la interfaz cierra la sesión y vuelve a la entrada; una caída de red no cierra nada. Mientras sea simulada, la sesión vive en `sessionStorage`: sobrevive a F5 y se pierde al cerrar la pestaña.

El enrutador muestra a cada rol solo las áreas que le corresponden. Eso es una comodidad: lo que protege el dato es la API y las políticas de la base.

## Agregar una página a un área

1. Crea `src/AREA/mi-pagina.js` con `ruta`, `titulo`, `endpoint` y `montar`. Para una tabla basta esto:

   ```js
   import { montarTabla } from "../comun/tabla.js";

   export const ruta = "jornadas";
   export const titulo = "Jornadas";
   export const endpoint = "/api/entregas/jornadas";

   export function montar(contenedor, { senal }) {
     montarTabla(contenedor, {
       titulo,
       singular: "Jornada",
       endpoint,
       columnas: [
         { clave: "nombre", titulo: "Nombre", tipo: "texto" },
         { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
       ],
       vacio: "Aquí aparecerán las jornadas de tu entidad.",
       senal,
     });
   }
   ```

2. Agrégala a `paginas` en `src/AREA/area.js`. El menú lateral la muestra sola.

Los tipos de columna son `texto`, `fecha`, `fechahora`, `entero`, `decimal`, `pesos`, `proporcion` y `codigo`; `ancho: true` oculta la columna en celular. Una página que no sea tabla dibuja con `el()` de `src/comun/dom.js` y pasa `senal` a `obtener(ruta, { signal: senal })` para cancelar la consulta si la persona cambia de pantalla. Para un área nueva, crea la carpeta con su `area.js` (`id`, `titulo`, `roles`, `paginas`).

`npm run probar` toma el `endpoint` de cada página, así que una página nueva queda probada sin tocar el script.

## Reglas de esta interfaz

- Todo texto que llega de la API se escribe con `textContent` (`el()` lo hace); nunca con `innerHTML`.
- Las cifras y fechas salen de `src/comun/formato.js`: miles con punto, decimales con coma, fechas `dd/mm/aaaa` y horas de 24 horas en Bogotá.
- Una celda o un campo vacío dice "sin dato". Cada tabla lleva su fuente y la hora de la consulta.
- No hay botón "Borrar": los registros se anulan con motivo (regla 2 de `AGENTS.md`).
- Solo datos ficticios. Ningún secreto ni llave en este directorio.
