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

test("CL-7 falla cerrado: sin versión de geometría o con otra, no hay mapa", () => {
  assert.equal(d.motivoSinMapa("v1", "v1"), null);
  assert.equal(d.motivoSinMapa("v2", "v1"), d.GEOMETRIA_DISTINTA);
  assert.equal(d.motivoSinMapa(undefined, "v1"), d.GEOMETRIA_SIN_VERSION);
  assert.equal(d.motivoSinMapa(null, "v1"), d.GEOMETRIA_SIN_VERSION);
});

test("la gráfica rotula la cifra protegida y no dibuja un marco vacío", () => {
  const cortos = { entregas_programadas: "Programadas", entregas_reportadas: "Reportadas", entregas_confirmadas: "Confirmadas" };
  const s = d.serieDeEntregas({ entregas_programadas: 12, entregas_reportadas: "reservado", entregas_confirmadas: "menos de 5" }, cortos);
  assert.deepEqual(s.valores, [12, null, null]);
  assert.deepEqual(s.etiquetas, ["Programadas", "Reportadas (dato protegido)", "Confirmadas (menos de 5)"]);
  assert.equal(s.hayNumeros, true);
  const todo = d.serieDeEntregas({ entregas_programadas: "reservado", entregas_reportadas: "menos de 5" }, cortos);
  assert.equal(todo.hayNumeros, false);
  assert.ok(!todo.valores.includes(0), "una cifra suprimida nunca se vuelve cero");
});

test("la explicación de cifras ocultas aparece solo si hay alguna", () => {
  assert.equal(d.hayCifrasOcultas([{ entregas_confirmadas: 7 }, null]), false);
  assert.equal(d.hayCifrasOcultas([{ entregas_confirmadas: "reservado" }]), true);
  assert.equal(d.hayCifrasOcultas([{ personas_atendidas: "menos de 5" }]), true);
});

test("el intervalo de renovación es el max-age de la API (ADR 0010)", async () => {
  const rutas = await readFile(path.join(src, "..", "..", "src", "app", "modulos", "observatorio", "rutas.py"), "utf8");
  const segundos = Number(/INTERVALO_SEGUNDOS = (\d+)/.exec(rutas)?.[1]);
  assert.equal(d.INTERVALO_CORTE_MS, segundos * 1000);
});

test("embudo: cinco pasos, verificados sin dato y barra solo para números", () => {
  const pasos = d.pasosDe({ personas_registradas: 28, personas_con_apoyo: "reservado", personas_con_entrega: 13, personas_atendidas: 13 });
  assert.deepEqual(pasos.map((p) => p.titulo), ["Registrados", "Verificados", "Con apoyo", "Entregados", "Confirmados por quien recibe"]);
  assert.equal(d.textoDeCifra(pasos[1].valor), "sin dato");
  assert.equal(pasos[1].ancho, null);
  assert.equal(d.textoDeCifra(pasos[2].valor), d.DATO_PROTEGIDO);
  assert.equal(pasos[2].ancho, null, "una cifra protegida no se dibuja como barra");
  assert.deepEqual([pasos[0].ancho, pasos[3].ancho, pasos[4].ancho], [100, 46, 46]);
});

test("embudo: sin registrados publicados no hay barras", () => {
  const pasos = d.pasosDe({ personas_registradas: "menos de 5", personas_con_apoyo: 0, personas_con_entrega: 0, personas_atendidas: 0 });
  assert.ok(pasos.every((p) => p.ancho === null));
});

test("cada ciudad tiene su límite municipal oficial con DIVIPOLA y fuente, y nada más", async () => {
  const carpeta = path.join(src, "zonas", "limites");
  const esperado = { cali: "76001", pereira: "66001", manizales: "17001" };
  const archivos = (await readdir(carpeta)).filter((f) => f.endsWith(".geojson")).sort();
  assert.deepEqual(archivos, ["cali.geojson", "manizales.geojson", "pereira.geojson"]);
  for (const archivo of archivos) {
    const g = JSON.parse(await readFile(path.join(carpeta, archivo), "utf8"));
    assert.equal(g.features.length, 1);
    const p = g.features[0].properties;
    assert.deepEqual(Object.keys(p).sort(), ["consultado", "divipola", "fuente", "municipio", "simplificacion"]);
    assert.equal(p.divipola, esperado[archivo.replace(".geojson", "")]);
    assert.match(p.fuente, /^DANE, Marco Geoestadístico Nacional/);
  }
});

const ex = await import(pathToFileURL(path.join(src, "observatorio", "exportar.js")).href);
const pr = await import(pathToFileURL(path.join(src, "observatorio", "prioridad-datos.js")).href);

test("comparación: proporción solo con dos cifras publicadas", () => {
  const filas = d.proporciones([
    { ciudad: "Pereira", personas_registradas: 29, personas_atendidas: 16 },
    { ciudad: "Cali", personas_registradas: 39, personas_atendidas: "reservado" },
  ]);
  assert.deepEqual(filas.map((f) => f.porcentaje), [55, null]);
});

test("CSV de la vista: mismo corte, cifras protegidas con su rótulo y sin sumar celdas", () => {
  const texto = ex.csvDeLaVista({
    corte: { generado_en: "2026-12-13T11:50:00+00:00", k: 5, geometria: "abc" },
    ciudad: "Manizales",
    total: { personas_registradas: 28, personas_con_apoyo: "reservado", personas_con_entrega: 13, personas_atendidas: 13 },
    zonas: [{ zona_codigo: "MANIZALES-004", personas_registradas: "menos de 5" }],
    prioridad: { features: [{ properties: { zona: "MZL-H-0001", comuna: "Comuna 1; centro", prioridad: 1, puntaje: 0.9, negocios_estimados: null, afectacion: "alta" } }] },
    fichaPrioridad: { metodo_version: "hex400-v1", corte: "2026-12-12", fuentes_por_ciudad: { Manizales: "DANE" } },
  });
  assert.ok(texto.startsWith("﻿"));
  assert.match(texto, /Con apoyo;Dato protegido/);
  assert.match(texto, /Verificados;sin dato/);
  assert.match(texto, /MANIZALES-004;sin dato;menos de 5/);
  assert.match(texto, /"Comuna 1; centro"/, "un separador dentro del texto va entre comillas");
  assert.match(texto, /menos de 5 o sin dato/);
  assert.ok(!/seudonimo|documento|telefono/i.test(texto));
  assert.equal(ex.nombreDeArchivo("Manizales", { generado_en: "2026-12-13T11:50:00+00:00" }), "traza-observatorio-manizales-2026-12-13.csv");
});

test("prioridad: resumen por prioridad y afectación, y titular que concluye", async () => {
  const g = JSON.parse(await readFile(path.join(src, "zonas", "prioridad", "pereira.geojson"), "utf8"));
  const filas = pr.resumenDePrioridad(g);
  assert.equal(filas.reduce((s, f) => s + f.total, 0), g.features.length);
  for (const f of filas) assert.equal(Object.values(f.porAfectacion).reduce((a, b) => a + b, 0), f.total);
  assert.match(pr.titularDePrioridad(g, "Pereira"), /^\d+ de las \d+ zonas de prioridad 1 en Pereira tienen daño alto observado$/);
  for (const ciudad of ["cali", "pereira", "manizales"]) {
    const capa = JSON.parse(await readFile(path.join(src, "zonas", "prioridad", `${ciudad}.geojson`), "utf8"));
    for (const f of capa.features) {
      assert.deepEqual(Object.keys(f.properties).sort(), ["afectacion", "comuna", "negocios_estimados", "prioridad", "puntaje", "zona"]);
      assert.ok(f.properties.negocios_estimados === null || f.properties.negocios_estimados >= 5);
    }
  }
});

test("cinco preguntas: barras por desglose, semana legible y cifra protegida sin barra", () => {
  const total = { desgloses: { cuando: [{ categoria: "Semana del 2026-12-07", valor: 18 }, { categoria: "Semana del 2026-11-30", valor: "reservado" }] } };
  const filas = d.barrasDe(total, "cuando");
  assert.deepEqual(filas.map((f) => f.rotulo), ["Semana del 07/12/2026", "Semana del 30/11/2026"]);
  assert.deepEqual(filas.map((f) => f.ancho), [100, null]);
  assert.deepEqual(d.barrasDe({}, "que"), []);
});
