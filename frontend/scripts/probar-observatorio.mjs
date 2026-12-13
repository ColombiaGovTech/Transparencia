// Prueba del observatorio sin navegador: `node --test scripts/probar-observatorio.mjs` (issue #20).
// Fija cómo se nombran y clasifican las cifras que llegan suprimidas de la API, que la página no
// suma celdas ni deduce cifras protegidas, y que la geometría versionada solo trae identificadores.
import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const src = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src");
const d = await import(pathToFileURL(path.join(src, "observatorio", "cifras-datos.js")).href);
const { nombreDeCiudad } = await import(pathToFileURL(path.join(src, "observatorio", "ciudades.js")).href);

const CORTE = {
  k: 5,
  datos: [
    { zona_codigo: "CALI-002", ciudad: "Cali", entregas_confirmadas: 7, entregas_reportadas: 0 },
    { zona_codigo: "CALI-001", ciudad: "Cali", entregas_confirmadas: "menos de 5", entregas_reportadas: "reservado" },
    { zona_codigo: "PEI-001", ciudad: "Pereira", entregas_confirmadas: 0, entregas_reportadas: 0 },
  ],
  ciudades: [{ ciudad: "Cali", entregas_confirmadas: 12 }, { ciudad: "Pereira", entregas_confirmadas: "reservado" }],
};

test("las cifras suprimidas se nombran, nunca se muestran como cero", () => {
  assert.equal(d.textoDeCifra(7), "7");
  assert.equal(d.textoDeCifra(0), "0");
  assert.equal(d.textoDeCifra(1234), "1.234");
  assert.equal(d.textoDeCifra("menos de 5"), "menos de 5");
  assert.equal(d.textoDeCifra("reservado"), "Dato protegido");
  assert.equal(d.textoDeCifra(null), "sin dato");
  assert.equal(d.tipoDeCifra("menos de 5"), "menos");
  assert.equal(d.tipoDeCifra("reservado"), "protegido");
});

test("las clases de gris tienen cortes escritos y no clasifican lo suprimido", () => {
  assert.equal(d.claseDe(0).etiqueta, "0");
  assert.equal(d.claseDe(5).etiqueta, "5 a 9");
  assert.equal(d.claseDe(19).etiqueta, "10 a 19");
  assert.equal(d.claseDe(250).etiqueta, "20 o más");
  assert.equal(d.claseDe("menos de 5"), null);
  assert.equal(d.claseDe("reservado"), null);
});

test("el titular usa el total que publica la API, no una suma de zonas", () => {
  assert.equal(d.titularDe(CORTE, "Cali"), "12 entregas confirmadas por los beneficiarios en Cali");
  assert.match(d.titularDe(CORTE, "Pereira"), /protegida/);
});

test("ciudades y zonas salen ordenadas del corte; una ciudad sin registros no se omite", () => {
  assert.deepEqual(d.ciudadesDe(CORTE), ["Cali", "Pereira"]);
  assert.deepEqual(d.zonasDe(CORTE, "Cali").map((z) => z.zona_codigo), ["CALI-001", "CALI-002"]);
  assert.equal(d.zonasDe(CORTE, "Pereira").length, 1);
});

test("programadas, reportadas y confirmadas son métricas separadas", () => {
  assert.deepEqual(d.METRICAS_DE_ENTREGA.map((m) => m.clave), ["entregas_programadas", "entregas_reportadas", "entregas_confirmadas"]);
});

test("el área pública no carga el portal ni capas operativas", async () => {
  for (const nombre of await readdir(path.join(src, "observatorio"))) {
    const texto = await readFile(path.join(src, "observatorio", nombre), "utf8");
    assert.ok(!/\.\.\/entidad\/|\.\.\/entregador\/|\.\.\/comerciante\//.test(texto), `${nombre} importa otra área`);
    assert.ok(!/EventSource|WebSocket/.test(texto), `${nombre}: conexión persistente`);
    assert.ok(!/credentials:\s*"include"/.test(texto), `${nombre}: credenciales`);
  }
});

test("la geometría versionada solo trae el identificador de cada zona, a 6 decimales", async () => {
  const carpeta = path.join(src, "zonas");
  const archivos = (await readdir(carpeta)).filter((f) => f.endsWith(".geojson"));
  assert.ok(archivos.length > 0);
  for (const archivo of archivos) {
    const g = JSON.parse(await readFile(path.join(carpeta, archivo), "utf8"));
    for (const f of g.features) {
      assert.deepEqual(Object.keys(f.properties), ["zona_codigo"]);
      for (const [lon, lat] of f.geometry.coordinates.flat(1)) {
        assert.ok(String(lon).split(".")[1].length <= 6 && String(lat).split(".")[1].length <= 6);
      }
    }
  }
  assert.equal(nombreDeCiudad("Medellín"), "medellin");
});
