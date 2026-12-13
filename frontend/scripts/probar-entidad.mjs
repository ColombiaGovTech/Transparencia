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
const { agruparPorArchivo } = await importar("entidad", "importaciones-datos.js");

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

test("entidad y admin ven todas las áreas; consulta solo las de lectura (CA-1, CA-4)", () => {
  const todas = area.paginas.map((p) => p.ruta);
  assert.deepEqual(menu("entidad"), todas);
  assert.deepEqual(menu("admin"), todas);
  const consulta = menu("consulta");
  for (const r of ["importaciones", "coincidencias", "puntaje"]) {
    assert.ok(!consulta.includes(r), `consulta no ve ${r} en el menú`);
    assert.equal(destino("consulta", r), "denegada", `consulta recibe acceso denegado en ${r}`);
  }
  for (const r of ["inicio", "registros-ayuda", "jornadas", "entregas", "mapa-operativo"]) assert.ok(consulta.includes(r), r);
  assert.deepEqual(QUE_OPERAN, ["entidad", "admin"]);
});

test("una cuenta sin rol no entra a ningún área del portal (CL-5)", () => {
  assert.deepEqual(menu(null), []);
  assert.equal(resolver({ hash: "", sesion: sesion(null), areas: AREAS }).tipo, "sin-rol");
  assert.equal(destino(null, "inicio"), "denegada");
});

test("el estado vacío conserva el texto fijado (CL-4)", () => {
  assert.equal(TEXTOS.vacio, "Todavía no hay registros en esta área.");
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
