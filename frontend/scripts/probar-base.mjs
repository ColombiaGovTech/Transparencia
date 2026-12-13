// Prueba de la base de la interfaz sin navegador: `node --test scripts/probar-base.mjs`.
// Fija cómo decide el enrutador (comun/rutas.js) y que cada área se describa sin cargar su código.
import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const src = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src");
const { resolver, areasVisibles, partesDelHash } = await import(pathToFileURL(path.join(src, "comun", "rutas.js")).href);

const cargar = () => Promise.resolve({ default: () => null });
const AREAS = [
  { id: "observatorio", titulo: "Observatorio", roles: [], publica: true, paginas: [{ ruta: "estado", titulo: "Estado", endpoint: "/api/health", cargar }] },
  {
    id: "entidad",
    titulo: "Entidad",
    roles: ["entidad", "admin", "consulta"],
    paginas: [
      { ruta: "inicio", titulo: "Inicio", endpoint: "/x", cargar },
      { ruta: "importaciones", titulo: "Importaciones", endpoint: "/x", roles: ["entidad", "admin"], cargar },
    ],
  },
  { id: "entregador", titulo: "Entregador", roles: ["entregador"], paginas: [{ ruta: "mis-entregas", titulo: "Mis", endpoint: "/x", cargar }] },
];
const s = (rol) => ({ nombre: "Persona ficticia", rol });

test("partes del hash", () => {
  assert.deepEqual(partesDelHash("#/entidad/inicio"), ["entidad", "inicio"]);
  assert.deepEqual(partesDelHash(""), []);
  assert.deepEqual(partesDelHash("#/"), []);
});

test("sin sesión: lo público, la entrada, y lo privado lleva a la portada pública", () => {
  assert.equal(resolver({ hash: "#/observatorio/estado", sesion: null, areas: AREAS }).tipo, "pagina");
  assert.equal(resolver({ hash: "#/entrada", sesion: null, areas: AREAS }).tipo, "entrada");
  const r = resolver({ hash: "#/entidad/inicio", sesion: null, areas: AREAS });
  assert.equal(r.area.id, "observatorio");
  assert.equal(r.redirigir, "#/observatorio/estado");
});

test("con sesión, la raíz y la entrada llevan a la primera área privada del rol", () => {
  assert.equal(resolver({ hash: "", sesion: s("entidad"), areas: AREAS }).redirigir, "#/entidad/inicio");
  assert.equal(resolver({ hash: "#/entrada", sesion: s("entregador"), areas: AREAS }).redirigir, "#/entregador/mis-entregas");
});

test("un rol que no es del área recibe acceso denegado (comerciante o entregador en el portal)", () => {
  for (const rol of ["comerciante", "entregador"]) {
    assert.equal(resolver({ hash: "#/entidad/inicio", sesion: s(rol), areas: AREAS }).tipo, "denegada", rol);
  }
});

test("roles por página: el menú no la ofrece y la dirección directa es denegada", () => {
  const consulta = areasVisibles(AREAS, s("consulta")).find((a) => a.id === "entidad");
  assert.deepEqual(consulta.paginas.map((p) => p.ruta), ["inicio"]);
  assert.equal(resolver({ hash: "#/entidad/importaciones", sesion: s("consulta"), areas: AREAS }).tipo, "denegada");
  assert.equal(resolver({ hash: "#/entidad/importaciones", sesion: s("entidad"), areas: AREAS }).tipo, "pagina");
});

test("sesión sin rol: ninguna área privada", () => {
  assert.equal(resolver({ hash: "", sesion: s(null), areas: AREAS }).tipo, "sin-rol");
  assert.equal(resolver({ hash: "#/entidad/inicio", sesion: s(null), areas: AREAS }).tipo, "denegada");
  assert.deepEqual(areasVisibles(AREAS, s(null)).map((a) => a.id), ["observatorio"]);
});

test("una dirección que no existe lo dice", () => {
  assert.equal(resolver({ hash: "#/nada/x", sesion: s("entidad"), areas: AREAS }).tipo, "inexistente");
  assert.equal(resolver({ hash: "#/entidad/nada", sesion: s("entidad"), areas: AREAS }).tipo, "inexistente");
});

test("cada area.js se describe sin importar React ni sus páginas", async () => {
  for (const d of await readdir(src, { withFileTypes: true })) {
    if (!d.isDirectory() || d.name === "comun") continue;
    const archivo = path.join(src, d.name, "area.js");
    let texto;
    try {
      texto = await readFile(archivo, "utf8");
    } catch {
      continue;
    }
    assert.ok(!/^import /m.test(texto) || !/\.jsx["']/.test(texto.split("\n").filter((l) => l.startsWith("import ")).join("\n")), `${d.name}: area.js no importa .jsx de forma estática`);
    const area = (await import(pathToFileURL(archivo).href)).default;
    for (const p of area.paginas) {
      assert.equal(typeof p.cargar, "function", `${d.name}/${p.ruta}: cargar`);
      assert.ok(p.endpoint?.startsWith("/api/"), `${d.name}/${p.ruta}: endpoint`);
    }
  }
});

test("el tema no trae colores ni letras por defecto de Tailwind", async () => {
  const css = (await readFile(path.join(src, "comun", "estilos.css"), "utf8")).replace(/\/\*[\s\S]*?\*\//g, "");
  assert.match(css, /--color-\*: initial;/);
  assert.match(css, /--font-\*: initial;/);
  assert.ok(!/inter\b|violet|indigo|purple/i.test(css));
});
