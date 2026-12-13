// Prueba del mapa operativo (issue #21) sin navegador: `node --test scripts/probar-operativo.mjs`.
// Comprueba la unión de entregas con negocios, los grupos (CA-3), el resumen por jornada (CA-11),
// los filtros y los textos fijados (CL-4, CL-5). Datos ficticios armados aquí.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const aqui = path.dirname(fileURLToPath(import.meta.url));
const src = path.join(aqui, "..", "src");
const m = await import(pathToFileURL(path.join(src, "entidad", "operativo-datos.js")).href);

const jornadas = [
  { id: "j1", nombre: "Jornada Norte", zona_codigo: "Z1" },
  { id: "j2", nombre: "Jornada Centro", zona_codigo: "Z2" },
];
const negocios = [
  { id: "n1", beneficiario_id: "b1", nombre: "Tienda Uno", zona_codigo: "Z9", ubicacion: { type: "Point", coordinates: [-76.5, 3.4] } },
  { id: "n2", beneficiario_id: "b1", nombre: "Tienda Uno bis", zona_codigo: "Z1", ubicacion: { type: "Point", coordinates: [-76.6, 3.5] } },
  { id: "n3", beneficiario_id: "b2", nombre: "Panadería", zona_codigo: "Z2", ubicacion: null },
  { id: "n4", beneficiario_id: "b3", nombre: "Anulado", zona_codigo: "Z2", anulado_en: "2026-12-01T00:00:00Z", ubicacion: { type: "Point", coordinates: [0, 0] } },
];
const entregas = [
  { id: "e1", jornada_id: "j1", beneficiario_id: "b1", estado: "programada" },
  { id: "e2", jornada_id: "j1", beneficiario_id: "b1", estado: "confirmada" },
  { id: "e3", jornada_id: "j2", beneficiario_id: "b2", estado: "reportada" },
  { id: "e4", jornada_id: "j2", beneficiario_id: "b2", estado: "observada" },
  { id: "e5", jornada_id: "j2", beneficiario_id: "b3", estado: "asignada", anulado_en: "2026-12-02T00:00:00Z" },
  { id: "e6", jornada_id: "j2", beneficiario_id: "b2", estado: "desconocido" },
];

test("grupos: anulada y observada cuentan como fallidas; un estado desconocido se descarta", () => {
  assert.equal(m.grupoDe({ estado: "en_camino" }), "pendientes");
  assert.equal(m.grupoDe({ estado: "observada" }), "fallidas");
  assert.equal(m.grupoDe({ estado: "confirmada", anulado_en: "x" }), "fallidas");
  assert.equal(m.etiquetaDe({ estado: "asignada", anulado_en: "x" }), "Cancelada");
  assert.equal(m.etiquetaDe({ estado: "reportada" }), "Reportada como entregada");
  const items = m.unir({ entregas, negocios, jornadas });
  assert.deepEqual(items.map((x) => x.id), ["e1", "e2", "e3", "e4", "e5"]);
});

test("unión: el negocio de la zona de la jornada, sin negocios anulados y sin ubicación si no hay punto", () => {
  const items = m.unir({ entregas, negocios, jornadas });
  const e1 = items.find((x) => x.id === "e1");
  assert.equal(e1.negocio, "Tienda Uno bis");
  assert.deepEqual(e1.punto, { lat: 3.5, lon: -76.6 });
  assert.equal(items.find((x) => x.id === "e3").punto, null);
  const e5 = items.find((x) => x.id === "e5");
  assert.equal(e5.negocio, null);
  assert.equal(e5.punto, null);
});

test("resumen por jornada y filtros", () => {
  const items = m.unir({ entregas, negocios, jornadas });
  assert.deepEqual(m.resumenPorJornada(items), [
    { jornadaId: "j2", jornada: "Jornada Centro", zona: "Z2", pendientes: 0, reportadas: 1, confirmadas: 0, fallidas: 2 },
    { jornadaId: "j1", jornada: "Jornada Norte", zona: "Z1", pendientes: 1, reportadas: 0, confirmadas: 1, fallidas: 0 },
  ]);
  assert.equal(m.filtrar(items, { jornadaId: "j2" }).length, 3);
  assert.deepEqual(m.filtrar(items, { jornadaId: "j2", grupo: "fallidas" }).map((x) => x.id), ["e4", "e5"]);
  assert.equal(m.filtrar(items).length, 5);
});

test("textos fijados y sondeo de 15 s", async () => {
  assert.equal(m.SIN_ENTREGAS, "No hay entregas en curso.");
  assert.equal(m.SIN_UBICACION, "Sin ubicación");
  assert.equal(m.INTERVALO_SONDEO_MS, 15000);
  const pagina = await readFile(path.join(src, "entidad", "mapa-operativo.jsx"), "utf8");
  assert.match(pagina, /SIN_ENTREGAS/);
  assert.match(pagina, /SIN_UBICACION/);
});

test("el mapa operativo no se ofrece en el área pública", async () => {
  const area = await readFile(path.join(src, "observatorio", "area.js"), "utf8").catch(() => "");
  assert.doesNotMatch(area, /mapa-operativo/);
});
