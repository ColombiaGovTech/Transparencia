// Prueba del catálogo de oferta sin navegador: `node --test scripts/probar-oferta.mjs` (tarea T5).
// Fija que los filtros se aplican al elegirlos, sin botón, y que existe el filtro por entidad.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const src = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src");
const f = await import(pathToFileURL(path.join(src, "oferta", "filtros.js")).href);
const catalogo = readFileSync(path.join(src, "oferta", "catalogo.jsx"), "utf8");

test("la consulta lleva solo los filtros elegidos, incluida la entidad", () => {
  assert.equal(f.rutaDeOfertas(f.VACIO), "/api/oferta/ofertas");
  assert.equal(f.rutaDeOfertas({ ...f.VACIO, entidad: "bancoldex" }), "/api/oferta/ofertas?entidad=bancoldex");
  assert.equal(
    f.rutaDeOfertas({ ...f.VACIO, foco: "credito", ciudad: "Cali", texto: "café" }),
    "/api/oferta/ofertas?foco=credito&ciudad=Cali&texto=caf%C3%A9",
  );
  assert.equal(f.hayFiltros(f.VACIO), false);
  assert.equal(f.hayFiltros({ ...f.VACIO, entidad: "sena" }), true);
});

test("los filtros se aplican al elegir: no hay botón de aplicar ni formulario que enviar", () => {
  assert.ok(!catalogo.includes("Aplicar filtros"), "sin botón Aplicar filtros");
  assert.ok(!catalogo.includes("onSubmit"), "sin envío de formulario");
  assert.ok(catalogo.includes("Limpiar filtros"), "conserva Limpiar filtros");
});

test("el catálogo ofrece el filtro por entidad con la lista que da la API", () => {
  assert.ok(catalogo.includes('etiqueta="Entidad"'));
  assert.ok(catalogo.includes("datos.entidades"));
});
