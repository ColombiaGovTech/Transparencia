// Prueba del portal de la entidad (issue #14) sin navegador: `node --test scripts/probar-entidad.mjs`.
// Con el enrutador común (comun/rutas.js) comprueba qué ofrece y qué niega el portal a cada rol
// (CA-1, CA-4, CA-5, CL-5), los textos fijados y que ningún archivo del área traiga datos.
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const aqui = path.dirname(fileURLToPath(import.meta.url));
const src = path.join(aqui, "..", "src");
const carpeta = path.join(src, "entidad");
const importar = (...partes) => import(pathToFileURL(path.join(src, ...partes)).href);

const { default: area } = await importar("entidad", "area.js");
const { TEXTOS, QUE_OPERAN } = await importar("entidad", "roles.js");
const { resolver, areasVisibles } = await importar("comun", "rutas.js");
const { agruparPorArchivo, RUTA_PREVIA, RUTA_IMPORTAR, CAMPOS_DESTINO, mapeoInicial, cuerpoDelMapeo, certezaAcotada, camposDelEnvio } =
  await importar("entidad", "importaciones-datos.js");

const { motivoLegible, motivosLegibles } = await importar("entidad", "coincidencias-datos.js");

const AREAS = [area];
const sesion = (rol) => ({ nombre: "Persona ficticia", rol });
const menu = (rol) => (areasVisibles(AREAS, sesion(rol))[0]?.paginas ?? []).map((p) => p.ruta);
const destino = (rol, ruta) => resolver({ hash: `#/entidad/${ruta}`, sesion: sesion(rol), areas: AREAS }).tipo;

test("cada página declara ruta, título, endpoint, descripción y carga aparte", () => {
  for (const p of area.paginas) {
    for (const campo of ["ruta", "titulo", "endpoint", "descripcion"]) assert.equal(typeof p[campo], "string", `${p.ruta}.${campo}`);
    assert.ok(p.endpoint.startsWith("/api/"));
    assert.equal(typeof p.cargar, "function");
  }
  assert.equal(area.paginas[0].ruta, "inicio", "el inicio del portal va primero");
  assert.equal(new Set(area.paginas.map((p) => p.ruta)).size, area.paginas.length);
});

test("el portal admite los tres roles de entidad y ningún otro (CA-5)", () => {
  assert.deepEqual([...area.roles].sort(), ["admin", "consulta", "entidad"]);
  assert.ok(!area.publica);
  for (const rol of ["comerciante", "entregador"]) {
    assert.deepEqual(menu(rol), [], `${rol}: sin menú del portal`);
    assert.equal(destino(rol, "inicio"), "denegada", `${rol}: acceso rechazado`);
  }
});

test("los tres roles de entidad ven las pantallas de lectura, como la API (CA-1, #47)", () => {
  const todas = area.paginas.map((p) => p.ruta);
  for (const rol of ["entidad", "admin", "consulta"]) assert.deepEqual(menu(rol), todas, rol);
  assert.deepEqual(QUE_OPERAN, ["entidad", "admin"], "las acciones de los issues de cada función quedan para estos roles");
});

test("una cuenta sin rol no entra a ningún área del portal (CL-5)", () => {
  assert.deepEqual(menu(null), []);
  assert.equal(resolver({ hash: "", sesion: sesion(null), areas: AREAS }).tipo, "sin-rol");
  assert.equal(destino(null, "inicio"), "denegada");
});

test("los textos fijados del issue están literales en el código (CL-2, CL-4, CL-5, CL-7, CA-4)", async () => {
  assert.equal(TEXTOS.vacio, "Todavía no hay registros en esta área.");
  const leer = (...p) => readFile(path.join(src, ...p), "utf8");
  assert.ok((await leer("comun", "api.js")).includes('"Su sesión venció. Inicie sesión de nuevo."'), "CL-2 en api.js");
  assert.ok((await leer("comun", "ui", "estado.jsx")).includes('"No pudimos conectar con el servidor. Intente de nuevo."'), "CL-7");
  const app = await leer("comun", "aplicacion.jsx");
  assert.ok(app.includes("Su cuenta no tiene un rol asignado en esta organización. Pida a la persona que administra su organización que le asigne uno."), "CL-5");
  assert.ok(app.includes('titulo="Acceso denegado"'), "CA-4");
});

test("ningún archivo del área trae datos, HTML crudo ni un botón Borrar", async () => {
  for (const nombre of await readdir(carpeta)) {
    const texto = (await readFile(path.join(carpeta, nombre), "utf8")).replace(/\/\/.*$/gm, "");
    assert.ok(!/dangerouslySetInnerHTML|innerHTML/.test(texto), `${nombre}: HTML crudo`);
    assert.ok(!/>\s*Borrar|["'`]Borrar/.test(texto), `${nombre}: Borrar`);
    assert.ok(!/\b\d{7,10}\b/.test(texto), `${nombre}: cifra que parece documento o teléfono`);
    assert.ok(!/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-/.test(texto), `${nombre}: identificador fijo`);
  }
});

test("importaciones agrupa por archivo, cuenta anulados y pone primero el más reciente", () => {
  const g = agruparPorArchivo([
    { archivo_origen: "a.csv", creado_en: "2026-12-01T10:00:00Z" },
    { archivo_origen: "a.csv", creado_en: "2026-12-02T10:00:00Z", anulado_en: "2026-12-03T00:00:00Z" },
    { archivo_origen: "", creado_en: "2026-12-04T10:00:00Z" },
  ]);
  assert.equal(g.length, 2);
  const a = g.find((x) => x.archivo === "a.csv");
  assert.deepEqual([a.registros, a.anulados, a.ultimo], [2, 1, "2026-12-02T10:00:00Z"]);
  assert.equal(g[0].archivo, "Sin archivo de origen");
  assert.deepEqual(agruparPorArchivo(undefined), []);
});

// La pantalla habla el mismo idioma que la API de ingesta (rutas.py y mapeo.py).
test("importaciones usa las rutas, los campos y el mapeo de la API de ingesta", async () => {
  assert.equal(RUTA_PREVIA, "/api/ingesta/previsualizaciones");
  assert.equal(RUTA_IMPORTAR, "/api/ingesta/importaciones");
  const api = await readFile(path.join(aqui, "..", "..", "src", "app", "modulos", "ingesta", "mapeo.py"), "utf8");
  const nombresApi = [...api.matchAll(/CampoDestino\("([a-z_]+)"/g)].map((m) => m[1]);
  assert.deepEqual(CAMPOS_DESTINO.map((c) => c.nombre), nombresApi);
  const rutas = await readFile(path.join(aqui, "..", "..", "src", "app", "modulos", "ingesta", "rutas.py"), "utf8");
  assert.ok(rutas.includes('@router.post("/previsualizaciones")') && rutas.includes("certeza_fuente: float = Form(...)"));
  const previa = { mapeo: [{ columna: 0, encabezado: "Cédula", campo: "documento" }, { columna: 2, encabezado: "Rubro", campo: null }] };
  assert.deepEqual(mapeoInicial(previa), { 0: "documento", 2: "" });
  assert.equal(cuerpoDelMapeo({ 0: "documento", 2: "" }), JSON.stringify({ 0: "documento", 2: null }));
  assert.deepEqual([certezaAcotada("0,85"), certezaAcotada("2"), certezaAcotada("-1"), certezaAcotada("x")], [0.85, 0.9, 0, 0]);
  const campos = camposDelEnvio({ archivo: "A", hoja: "Dos", mapeo: { 0: "documento" }, certeza: "0,8" });
  assert.deepEqual(campos.map(([k]) => k), ["archivo", "hoja", "mapeo", "certeza_fuente"]);
  assert.equal(campos[3][1], "0.8");
  assert.deepEqual(camposDelEnvio({ archivo: "A", mapeo: {} }).map(([k]) => k), ["archivo"]);
});

// Los motivos de una coincidencia llegan como objetos (conciliacion/contrato.py) y se muestran en palabras.
test("coincidencias muestra los motivos en palabras y no como objetos", () => {
  const motivos = [
    { campo: "telefono_y_local", similitud: 1, aporte: 0.6, texto: "mismo teléfono y mismo local" },
    { campo: "telefono", similitud: 1, aporte: 0.25 },
    { campo: "nombre_negocio", similitud: 0.93, aporte: 0.06 },
    { campo: "ubicacion", similitud: 0.8, aporte: 0.02, distancia_m: 41.6 },
    { campo: "documento", similitud: 0, aporte: 0 },
  ];
  const texto = motivosLegibles(motivos).join("; ");
  assert.equal(texto, "mismo teléfono y mismo local; mismo teléfono; nombre del local (93 % parecido); ubicación cercana (42 m)");
  assert.ok(!texto.includes("[object Object]"));
  assert.equal(motivoLegible("texto plano"), "texto plano");
  assert.deepEqual(motivosLegibles(undefined), []);
});
