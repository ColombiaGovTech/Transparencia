// Prueba de humo de las rutas que usa cada área, con la sesión simulada.
//
//   Terminal 1:  make dev                (API con datos simulados, puerto 5001)
//                o: cd src && uvicorn app.main:app --port 8000
//   Terminal 2:  cd frontend-privado && npm run dev
//   Terminal 3:  cd frontend-privado && npm run probar
//
// Llama a través del servidor de desarrollo de la interfaz (así comprueba también el proxy
// de /api). Otra dirección: BASE_URL=http://127.0.0.1:4173 npm run probar (vite preview).
// Comprueba además que las personas de personas-ficticias.js coinciden con la semilla.
import { readFile, readdir } from "node:fs/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const BASE = (process.env.BASE_URL ?? "http://127.0.0.1:5173").replace(/\/+$/, "");
const aqui = path.dirname(fileURLToPath(import.meta.url));
const src = path.join(aqui, "..", "src");
const semilla = path.join(aqui, "..", "..", "src", "app", "datos_simulados", "usuarios.json");

const { PERSONAS } = await import(pathToFileURL(path.join(src, "comun", "personas-ficticias.js")));
const { cabecerasDe } = await import(pathToFileURL(path.join(src, "comun", "sesion.js")));

const areas = [];
for (const d of await readdir(src, { withFileTypes: true })) {
  if (!d.isDirectory() || d.name === "comun") continue;
  const archivo = path.join(src, d.name, "area.js");
  try {
    areas.push((await import(pathToFileURL(archivo))).default);
  } catch (e) {
    if (e.code !== "ERR_MODULE_NOT_FOUND") throw e;
  }
}

let fallos = 0;
const falla = (texto) => {
  fallos += 1;
  console.log(`  FALLA  ${texto}`);
};
const ok = (texto) => console.log(`  ok     ${texto}`);

console.log("Personas contra la semilla");
const usuarios = JSON.parse(await readFile(semilla, "utf8")).filas;
for (const p of PERSONAS) {
  const f = usuarios.find((u) => u.usuario_id === p.usuarioId);
  if (f && f.organizacion_id === p.organizacionId && f.rol === p.rol) ok(`${p.nombre} (${p.rol})`);
  else falla(`${p.nombre}: no coincide con usuarios.json`);
}

console.log(`\nRutas de cada área, vía ${BASE}`);
for (const p of PERSONAS) {
  for (const area of areas.filter((a) => a.roles.includes(p.rol))) {
    for (const pagina of area.paginas) {
      const r = await fetch(BASE + pagina.endpoint, { headers: { Accept: "application/json", ...cabecerasDe(p) } });
      const cuerpo = await r.json().catch(() => null);
      const etiqueta = `${p.nombre} -> ${area.id}/${pagina.ruta}  GET ${pagina.endpoint}`;
      if (r.status === 200 && Array.isArray(cuerpo?.datos) && cuerpo.total === cuerpo.datos.length) ok(`${etiqueta}  ${r.status}, ${cuerpo.total} filas`);
      else falla(`${etiqueta}  ${r.status}`);
    }
  }
}

console.log("\nSin sesión la API no entrega nada");
for (const area of areas) {
  const pagina = area.paginas[0];
  const r = await fetch(BASE + pagina.endpoint, { headers: { Accept: "application/json" } });
  if (r.status === 401) ok(`GET ${pagina.endpoint}  401`);
  else falla(`GET ${pagina.endpoint} sin cabeceras respondió ${r.status}, esperaba 401`);
}

console.log(fallos === 0 ? "\nTodo en orden." : `\n${fallos} fallo(s).`);
process.exit(fallos === 0 ? 0 : 1);
