// Prueba de humo de las rutas que usa cada área y de CORS con credenciales.
//
//   Terminal 1:  make dev                      (API con datos simulados, puerto 5001)
//                o: cd src && uvicorn app.main:app --port 8000
//   Terminal 2:  cd frontend && npm run probar
//
// Llama directo a la API, como lo hace el navegador desde la interfaz publicada en otro sitio:
// con la cabecera Origin, las cabeceras X-Traza-* de la sesión simulada y el preflight OPTIONS.
// Para que pase, el origen de la interfaz debe estar en `cors.allowedOrigins` de la API.
//
//   API_URL  dirección de la API              (por defecto http://127.0.0.1:8000)
//   ORIGEN   origen de la interfaz que se simula (por defecto http://localhost:5173)
//
// Comprueba además que las personas de personas-ficticias.js coinciden con la semilla.
import { readFile, readdir } from "node:fs/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

const API = (process.env.API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
const ORIGEN = process.env.ORIGEN ?? "http://localhost:5173";
const ORIGEN_AJENO = "https://sitio-ajeno.example";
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
const privadas = areas.filter((a) => !a.publica);
const publicas = areas.filter((a) => a.publica);

let fallos = 0;
const falla = (texto) => {
  fallos += 1;
  console.log(`  FALLA  ${texto}`);
};
const ok = (texto) => console.log(`  ok     ${texto}`);
const comprobar = (condicion, bien, mal) => (condicion ? ok(bien) : falla(mal));

// Lo que la interfaz envía en una llamada privada: Accept y las tres cabeceras de la sesión.
const cabecerasDelPreflight = ["accept", ...Object.keys(cabecerasDe(PERSONAS[0])).map((c) => c.toLowerCase())];

console.log("Personas contra la semilla");
const usuarios = JSON.parse(await readFile(semilla, "utf8")).filas;
for (const p of PERSONAS) {
  const f = usuarios.find((u) => u.usuario_id === p.usuarioId);
  comprobar(
    f && f.organizacion_id === p.organizacionId && f.rol === p.rol,
    `${p.nombre} (${p.rol})`,
    `${p.nombre}: no coincide con usuarios.json`,
  );
}

console.log(`\nPreflight OPTIONS desde ${ORIGEN} hacia ${API}`);
{
  const r = await fetch(`${API}${privadas[0].paginas[0].endpoint}`, {
    method: "OPTIONS",
    headers: {
      Origin: ORIGEN,
      "Access-Control-Request-Method": "GET",
      "Access-Control-Request-Headers": cabecerasDelPreflight.join(","),
    },
  });
  const permitidas = (r.headers.get("access-control-allow-headers") ?? "").toLowerCase();
  comprobar([200, 204].includes(r.status), `origen permitido: ${r.status}`, `origen permitido respondió ${r.status}`);
  comprobar(r.headers.get("access-control-allow-origin") === ORIGEN, `Allow-Origin es ${ORIGEN}`, `Allow-Origin es ${r.headers.get("access-control-allow-origin")}`);
  comprobar(r.headers.get("access-control-allow-credentials") === "true", "Allow-Credentials es true", `Allow-Credentials es ${r.headers.get("access-control-allow-credentials")}`);
  comprobar(
    cabecerasDelPreflight.every((c) => permitidas.includes(c)),
    `Allow-Headers incluye ${cabecerasDelPreflight.join(", ")}`,
    `Allow-Headers no incluye todas las cabeceras de la sesión: ${permitidas}`,
  );
  comprobar((r.headers.get("access-control-allow-methods") ?? "").includes("GET"), "Allow-Methods incluye GET", "Allow-Methods no incluye GET");
}
{
  const r = await fetch(`${API}${privadas[0].paginas[0].endpoint}`, {
    method: "OPTIONS",
    headers: { Origin: ORIGEN_AJENO, "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": cabecerasDelPreflight.join(",") },
  });
  comprobar(r.status === 403 && !r.headers.get("access-control-allow-origin"), `origen ajeno: ${r.status}, sin Allow-Origin`, `origen ajeno respondió ${r.status}`);
}

console.log(`\nRutas privadas de cada área, con sesión simulada y Origin ${ORIGEN}`);
for (const p of PERSONAS) {
  for (const area of privadas.filter((a) => a.roles.includes(p.rol))) {
    for (const pagina of area.paginas) {
      const r = await fetch(API + pagina.endpoint, { headers: { Accept: "application/json", Origin: ORIGEN, ...cabecerasDe(p) } });
      const cuerpo = await r.json().catch(() => null);
      const etiqueta = `${p.nombre} -> ${area.id}/${pagina.ruta}  GET ${pagina.endpoint}`;
      const datos = r.status === 200 && Array.isArray(cuerpo?.datos) && cuerpo.total === cuerpo.datos.length;
      const cors = r.headers.get("access-control-allow-origin") === ORIGEN && r.headers.get("access-control-allow-credentials") === "true";
      if (datos && cors) ok(`${etiqueta}  ${r.status}, ${cuerpo.total} filas, CORS con credenciales`);
      else falla(`${etiqueta}  ${r.status}${datos ? "" : ", cuerpo inesperado"}${cors ? "" : ", sin CORS con credenciales"}`);
    }
  }
}

console.log("\nSin sesión la API no entrega nada, y la respuesta es legible desde el origen");
for (const area of privadas) {
  const pagina = area.paginas[0];
  const r = await fetch(API + pagina.endpoint, { headers: { Accept: "application/json", Origin: ORIGEN } });
  const legible = r.headers.get("access-control-allow-origin") === ORIGEN;
  comprobar(r.status === 401 && legible, `GET ${pagina.endpoint}  401 con CORS`, `GET ${pagina.endpoint} sin cabeceras respondió ${r.status}${legible ? "" : " y sin CORS"}`);
}

console.log("\nRutas públicas, sin credenciales ni sesión");
for (const area of publicas) {
  for (const ruta of ["/api/health", "/api/hello"]) {
    const r = await fetch(API + ruta, { headers: { Accept: "application/json", Origin: ORIGEN } });
    const visible = r.headers.get("access-control-allow-origin") === ORIGEN;
    comprobar(r.status === 200 && visible, `${area.id}: GET ${ruta}  ${r.status}`, `${area.id}: GET ${ruta} respondió ${r.status}${visible ? "" : " y sin CORS"}`);
  }
}

console.log(fallos === 0 ? "\nTodo en orden." : `\n${fallos} fallo(s).`);
process.exit(fallos === 0 ? 0 : 1);
