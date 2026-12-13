// Prueba del cliente del chat de registro (issue #23) sin navegador: `node --test scripts/probar-registro.mjs`.
// Fija que el identificador de la conversación viaja en una cabecera y nunca en la dirección,
// que el chat no envía credenciales ni cabeceras de sesión, y que cada mensaje lleva su clave.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const src = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src");
const llamadas = [];
globalThis.fetch = async (url, opciones = {}) => {
  llamadas.push({ url, ...opciones });
  return { ok: true, status: 200, json: async () => ({ conversacion_id: "c-1" }) };
};
const api = await import(pathToFileURL(path.join(src, "registro", "cliente.js")).href);
const { tipoDeGrabacion } = await import(pathToFileURL(path.join(src, "registro", "grabadora.js")).href);
const { default: area } = await import(pathToFileURL(path.join(src, "registro", "area.js")).href);

test("el área del chat es pública y se describe sin cargar su página", () => {
  assert.equal(area.publica, true);
  const chat = area.paginas.find((p) => p.ruta === "chat");
  assert.equal(chat.endpoint, "/api/conversacion/aviso");
  assert.equal(typeof chat.cargar, "function");
});

test("el negocio afectado entra por la pregunta de primera vez (flujo I2)", async () => {
  assert.equal(area.paginas[0].ruta, "inicio", "la primera página del área es la entrada del negocio afectado");
  const fuente = readFileSync(path.join(src, "registro", "inicio.jsx"), "utf8");
  for (const destino of ["#/entrada", "#/registro/chat", "#/registro/seguir"]) {
    assert.ok(fuente.includes(`destino: "${destino}"`), `ofrece el camino ${destino}`);
  }
  assert.ok(fuente.indexOf('"#/entrada"') < fuente.indexOf('"#/registro/chat"'), "ofrece entrar antes que registrarse");
  const portada = readFileSync(path.join(src, "observatorio", "portada.jsx"), "utf8");
  assert.ok(portada.includes('href="#/registro/inicio">Soy un negocio afectado'), "la portada lleva a la entrada del negocio");
  assert.ok(portada.includes('href="#/registro/seguir"'), "seguir mi apoyo lleva a la consulta con número");
});

test("el identificador va en la cabecera, nunca en la dirección, y sin credenciales", async () => {
  llamadas.length = 0;
  const id = "8f7c0f4e-0000-4000-8000-000000000001";
  await api.enviarTexto(id, "Ana Ficticia", "clave-1");
  await api.corregir(id, "telefono", "3105550101");
  await api.confirmar(id, "clave-2");
  for (const l of llamadas) {
    assert.ok(!l.url.includes(id), `la dirección no lleva el identificador: ${l.url}`);
    assert.equal(l.headers["X-Traza-Conversacion"], id);
    assert.equal(l.credentials, "omit");
    assert.ok(!Object.keys(l.headers).some((h) => /^X-Traza-(Usuario|Organizacion|Rol)$/.test(h)), "sin cabeceras de sesión");
  }
  assert.equal(llamadas[0].headers["Idempotency-Key"], "clave-1");
  assert.deepEqual(JSON.parse(llamadas[2].body), { acepta_tratamiento: true });
});

test("el audio va como cuerpo crudo con su tipo, sin multipart", async () => {
  llamadas.length = 0;
  const blob = new Blob([new Uint8Array([1, 2, 3])], { type: "audio/webm;codecs=opus" });
  await api.enviarAudio("c-1", blob, "clave-3");
  assert.ok(llamadas[0].url.endsWith("/api/conversacion/audio"));
  assert.equal(llamadas[0].headers["Content-Type"], "audio/webm");
  assert.equal(llamadas[0].body, blob);
});

test("sin red el chat dice el texto fijado", async () => {
  globalThis.fetch = async () => {
    throw new TypeError("sin red");
  };
  await assert.rejects(api.abrir(), (e) => e.message === "No pudimos conectar con el servidor. Intente de nuevo." && e.estado === 0);
});

test("la grabación escoge el primer formato que el navegador admite", () => {
  assert.equal(tipoDeGrabacion((t) => t === "audio/mp4"), "audio/mp4");
  assert.equal(tipoDeGrabacion(() => false), "");
});
