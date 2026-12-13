// Prueba del cliente de sesión real (issue #12) sin navegador: `node --test scripts/probar-sesion.mjs`.
// Simula la interfaz en https://hackathon.arkoiot.com llamando a la API en otro origen.
// Comprueba que toda llamada va con credentials "include" a la dirección absoluta, que el
// token CSRF sale del cuerpo de la respuesta (nunca de document.cookie) y vive solo en
// memoria, y que al recargar se recupera con GET /api/identidad/sesion.
import assert from "node:assert/strict";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const SESION = pathToFileURL(path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "src", "comun", "sesion.js")).href;
const API = "https://api.arkoiot.com";

function almacen() {
  const datos = new Map();
  return {
    getItem: (k) => (datos.has(k) ? datos.get(k) : null),
    setItem: (k, v) => datos.set(k, String(v)),
    removeItem: (k) => datos.delete(k),
    datos,
  };
}

const local = almacen();
const llamadas = [];
let respuestas = [];
globalThis.localStorage = local;
globalThis.sessionStorage = almacen();
globalThis.window = { location: { hash: "" } };
globalThis.document = {
  get cookie() {
    throw new Error("sesion.js no debe leer document.cookie: desde otro origen no ve las cookies de la API");
  },
};
globalThis.fetch = async (url, opciones = {}) => {
  llamadas.push({ url, ...opciones });
  const [estado, cuerpo] = respuestas.shift() ?? [500, {}];
  return { ok: estado >= 200 && estado < 300, status: estado, json: async () => cuerpo };
};

let recargas = 0;
const cargar = () => import(`${SESION}?recarga=${recargas++}`); // cada import es una "recarga de página"
const esperar = () => new Promise((r) => setTimeout(r, 0));
const vence = new Date(Date.now() + 12 * 3600 * 1000).toISOString();
const SESION_API = { rol: "entidad", usuario_id: "u1", organizacion_id: "o1", nombre: "Analista (FICTICIO)", vence_en: vence, csrf: "TOKEN-1" };

test("entrar llama a la API absoluta con credenciales y guarda el CSRF solo en memoria", async () => {
  const s = await cargar();
  respuestas = [[200, SESION_API]];
  assert.deepEqual(await s.entrar({ tipo: "correo", identificador: "a@b.test", clave: "doce-letras!!" }), { ok: true });
  const [ingreso] = llamadas.splice(0);
  assert.equal(ingreso.url, `${API}/api/identidad/sesion`);
  assert.equal(ingreso.method, "POST");
  assert.equal(ingreso.credentials, "include");
  assert.deepEqual(s.cabecerasDeSesion(), { "X-CSRF-Token": "TOKEN-1" });
  assert.deepEqual(s.sesionActual(), { nombre: "Analista (FICTICIO)", rol: "entidad", organizacion: null });
  assert.ok(![...local.datos.values()].some((v) => v.includes("TOKEN-1")), "el CSRF no va a localStorage");
});

test("al recargar no pide la clave: confirma con GET /sesion y recupera el CSRF", async () => {
  respuestas = [[200, { ...SESION_API, csrf: "TOKEN-1" }]];
  const s = await cargar();
  assert.deepEqual(s.sesionActual()?.rol, "entidad", "se muestra la sesión de inmediato, sin parpadear la entrada");
  await esperar();
  const [reanudar] = llamadas.splice(0);
  assert.equal(reanudar.url, `${API}/api/identidad/sesion`);
  assert.equal(reanudar.method ?? "GET", "GET");
  assert.equal(reanudar.credentials, "include");
  assert.deepEqual(s.cabecerasDeSesion(), { "X-CSRF-Token": "TOKEN-1" });
});

test("una caída de red al recargar no cierra la sesión", async () => {
  const anterior = globalThis.fetch;
  globalThis.fetch = async () => { throw new TypeError("sin red"); };
  const s = await cargar();
  await esperar();
  globalThis.fetch = anterior;
  assert.equal(s.sesionEsReal(), true);
});

test("Salir cierra en el servidor con el CSRF y olvida la sesión", async () => {
  respuestas = [[200, SESION_API], [204, {}]];
  const s = await cargar();
  await esperar();
  llamadas.splice(0);
  s.cerrarSesion();
  const [cierre] = llamadas.splice(0);
  assert.equal(cierre.url, `${API}/api/identidad/sesion/cerrar`);
  assert.equal(cierre.method, "POST");
  assert.equal(cierre.credentials, "include");
  assert.deepEqual(cierre.headers, { "X-CSRF-Token": "TOKEN-1" });
  assert.equal(s.sesionActual(), null);
  assert.deepEqual(s.cabecerasDeSesion(), {});
});

test("un 401 al recargar cierra la sesión y deja el aviso", async () => {
  respuestas = [[200, SESION_API]];
  let s = await cargar();
  await s.entrar({ tipo: "telefono", identificador: "3990000001", clave: "246813" });
  llamadas.splice(0);
  respuestas = [[401, { detail: "No hay sesión." }]];
  s = await cargar();
  await esperar();
  assert.equal(s.sesionActual(), null);
  assert.equal(s.tomarAviso(), "Su sesión venció. Inicie sesión de nuevo.");  // CL-2 del #14
  assert.equal(globalThis.window.location.hash, "#/entrada", "vuelve a la entrada para repintar");
  assert.equal(llamadas.filter((l) => l.method === "POST").length, 0, "no intenta cerrar lo que el servidor ya rechazó");
  llamadas.splice(0);
});

test("datos incorrectos: devuelve el mensaje de la API y no guarda nada", async () => {
  const s = await cargar();
  respuestas = [[401, { detail: "Los datos de acceso no son correctos." }]];
  const r = await s.entrar({ tipo: "telefono", identificador: "3990000001", clave: "000001" });
  assert.deepEqual(r, { ok: false, mensaje: "Los datos de acceso no son correctos." });
  assert.equal(s.sesionActual(), null);
  llamadas.splice(0);
});

// ---------------------------------------------------------------- enlace de un solo uso (CA-25)

test("el enlace se toma del fragmento, se quita de la barra y no se envía al cargar", async () => {
  const reemplazos = [];
  globalThis.window = {
    location: { hash: "#v1.ENLACE-SECRETO", pathname: "/acceso", search: "" },
    history: { replaceState: (_e, _t, url) => reemplazos.push(url) },
  };
  local.datos.clear();
  llamadas.splice(0);
  const s = await cargar();
  await esperar();
  assert.equal(llamadas.length, 0, "cargar la página no gasta el enlace (vista previa de WhatsApp)");
  assert.equal(s.tomarEnlaceDeLaUrl(), "v1.ENLACE-SECRETO");
  assert.deepEqual(reemplazos, ["/acceso"]);
  globalThis.window = { location: { hash: "" } };
});

test("entrarConEnlace usa POST con credenciales y marca que falta crear la clave", async () => {
  local.datos.clear();
  const s = await cargar();
  respuestas = [[200, { ...SESION_API, rol: "comerciante", csrf: "TOKEN-E", debe_crear_clave: true }]];
  assert.deepEqual(await s.entrarConEnlace("v1.ENLACE"), { ok: true, debeCrearClave: true });
  const [uso] = llamadas.splice(0);
  assert.equal(uso.url, `${API}/api/identidad/enlace`);
  assert.equal(uso.method, "POST");
  assert.equal(uso.credentials, "include");
  assert.deepEqual(JSON.parse(uso.body), { enlace: "v1.ENLACE" });
  assert.equal(s.debeCrearClave(), true);
  assert.ok(![...local.datos.values()].some((v) => v.includes("ENLACE")), "el enlace no se guarda");
});

test("crearClave envía el CSRF y al terminar ya no pide crearla", async () => {
  const s = await cargar();
  respuestas = [[200, { ...SESION_API, rol: "comerciante", csrf: "TOKEN-E", debe_crear_clave: true }]];
  await s.entrarConEnlace("v1.ENLACE");
  llamadas.splice(0);
  respuestas = [[204, null]];
  assert.deepEqual(await s.crearClave("258147"), { ok: true });
  const [clave] = llamadas.splice(0);
  assert.equal(clave.url, `${API}/api/identidad/clave`);
  assert.equal(clave.headers["X-CSRF-Token"], "TOKEN-E");
  assert.equal(s.debeCrearClave(), false);
  assert.deepEqual(s.cabecerasDeSesion(), { "X-CSRF-Token": "TOKEN-E" });
});

test("una clave rechazada devuelve el mensaje de la API y no cambia la sesión", async () => {
  const s = await cargar();
  respuestas = [[200, { ...SESION_API, rol: "comerciante", csrf: "TOKEN-E", debe_crear_clave: true }]];
  await s.entrarConEnlace("v1.ENLACE");
  respuestas = [[422, { detail: "La clave no puede ser una serie de dígitos seguidos." }]];
  assert.deepEqual(await s.crearClave("123456"), { ok: false, mensaje: "La clave no puede ser una serie de dígitos seguidos." });
  assert.equal(s.debeCrearClave(), true);
});

test("un enlace usado o vencido devuelve el mensaje de la API y no deja sesión", async () => {
  local.datos.clear();
  const s = await cargar();
  respuestas = [[401, { detail: "Este enlace ya se usó, venció o fue reemplazado por uno más nuevo." }]];
  const r = await s.entrarConEnlace("v1.VIEJO");
  assert.equal(r.ok, false);
  assert.match(r.mensaje, /ya se usó/);
  assert.equal(s.sesionEsReal(), false);
});

test("crearClave con la sesión vencida avisa de usted y vuelve a la entrada", async () => {
  globalThis.window = { location: { hash: "" } };
  const s = await cargar();
  respuestas = [[200, { ...SESION_API, rol: "comerciante", csrf: "TOKEN-E", debe_crear_clave: true }]];
  await s.entrarConEnlace("v1.ENLACE");
  respuestas = [[401, { detail: "No hay sesión." }]];
  assert.deepEqual(await s.crearClave("258147"), { ok: false, mensaje: "Su sesión venció. Pida un enlace nuevo." });
  assert.equal(globalThis.window.location.hash, "#/entrada");
  assert.equal(s.sesionEsReal(), false);
});

test("los mensajes propios del cliente tratan de usted", async () => {
  const texto = await import("node:fs/promises").then((fs) => fs.readFile(new URL(SESION), "utf8"));
  const codigo = texto.split("\n").filter((l) => !l.trim().startsWith("//")).join("\n");
  const mensajes = [...codigo.matchAll(/"([^"\n]{12,})"/g)].map((m) => m[1]).filter((m) => /[a-záéíóú] /.test(m));
  const tuteo = /\b(tus?|te|entra|pide|intenta|abre|espera|usa|revisa)\b/i;
  assert.deepEqual(mensajes.filter((m) => tuteo.test(m)), []);
});
