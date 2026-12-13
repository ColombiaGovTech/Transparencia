// Sesión de las áreas privadas. ESTE ES EL ÚNICO ARCHIVO QUE SABE CÓMO SE AUTENTICA.
//
// Dos modos; el real manda cuando existe:
//
// 1. Sesión REAL (issue #12). `entrar({ tipo, identificador, clave })` llama a
//    POST {API_BASE_URL}/api/identidad/sesion con `credentials: "include"`. La API
//    está en otro origen (ADR 0012): deja la cookie HttpOnly __Host-traza-sesion en
//    su propio host, que este archivo nunca ve. El token CSRF llega en el cuerpo de
//    la respuesta (campo `csrf`): se guarda SOLO EN MEMORIA y se envía en la cabecera
//    X-CSRF-Token. Desde otro origen no se puede leer una cookie del host de la API,
//    así que el token nunca se busca en document.cookie.
//    Lo que se muestra (nombre, rol, vencimiento) se guarda en localStorage para que
//    recargar no pida la clave. Al cargar, `reanudarSesion()` llama a GET /sesion:
//    confirma que la sesión sigue viva y recupera el token CSRF. Un 401 cierra la
//    sesión; una caída de red o un 5xx no.
//      tipo "telefono": comerciante, clave de seis dígitos.
//      tipo "correo":   usuario de organización o entregador, contraseña de 12 o más.
//    La cookie viaja de hackathon.arkoiot.com a api.arkoiot.com porque son el mismo
//    sitio. Desde staging en *.pages.dev (otro sitio) el navegador no la envía: allí
//    se usa la sesión simulada hasta que staging tenga un dominio bajo arkoiot.com.
//
// 2. Sesión SIMULADA (solo datos ficticios): la persona escoge un usuario ficticio de la
//    semilla y el cliente envía sus claims en tres cabeceras X-Traza-*. La API la
//    rechaza en production.
//
// Contrato que usan el resto de los archivos (no cambia):
//
//   sesionActual()              -> { nombre, rol, organizacion } | null
//   cabecerasDeSesion()         -> cabeceras que api.js agrega a cada llamada
//   cerrarSesion(motivo?)       -> olvida la sesión; sin motivo (la persona dio Salir),
//                                  además la cierra en el servidor
//   tomarAviso()                -> motivo del último cierre forzado, una sola vez
//   (solo simulada) personasDisponibles(), iniciarSesion(id), cabecerasDe(persona)
//
// Agregado por el issue #12, para la pantalla de ingreso de cada área:
//
//   entrar({ tipo, identificador, clave }) -> Promise<{ ok: true } | { ok: false, mensaje }>
//   reanudarSesion()                       -> Promise<void>; confirma la sesión y trae el CSRF
//   sesionEsReal()                         -> true si hay sesión real guardada
//
// Enlace de un solo uso (CA-25), para el comerciante que se registró por WhatsApp. El
// enlace llega en el FRAGMENTO de la URL de la interfaz (/acceso#v1.xxxx), que el
// navegador no envía a ningún servidor. La pantalla NO lo usa al cargar: muestra un
// botón y solo al pulsarlo llama a entrarConEnlace(), que hace POST. Así la vista
// previa de WhatsApp, que abre el enlace, no lo gasta.
//
//   tomarEnlaceDeLaUrl()          -> el valor del fragmento, o null; lo quita de la barra
//   entrarConEnlace(valor)        -> Promise<{ ok: true, debeCrearClave } | { ok: false, mensaje }>
//   debeCrearClave()              -> true si la sesión real todavía no tiene clave
//   crearClave(clave)             -> Promise<{ ok: true } | { ok: false, mensaje }>; seis dígitos
import { API_BASE_URL } from "./entorno.js";
import { PERSONAS } from "./personas-ficticias.js";

// En production no hay sesión simulada: el rótulo habla solo de los datos.
export const ROTULO = "Datos ficticios";

const LLAVE = "traza.sesion-simulada";
const LLAVE_REAL = "traza.sesion";
const RUTA_SESION = "/api/identidad/sesion";
const RUTA_ENLACE = "/api/identidad/enlace";
const RUTA_CLAVE = "/api/identidad/clave";
// Textos para el comerciante: se le trata de usted (docs/diseno/lineamientos.md, redacción).
// VENCIDA es el aviso fijado en el CL-2 del #14.
const VENCIDA = "Su sesión venció. Inicie sesión de nuevo.";
const VENCIDA_ENLACE = "Su sesión venció. Pida un enlace nuevo.";
const SIN_CONEXION = "No hay conexión con el servidor. Sus datos no se enviaron; intente de nuevo.";
let enMemoria = null; // respaldo si el navegador no deja usar sessionStorage
let realEnMemoria = null; // respaldo si el navegador no deja usar localStorage
let csrf = null; // token CSRF de la sesión real: solo en memoria, nunca en almacenamiento
let aviso = null;

function irAEntrada() {
  // Tras un cierre forzado, la interfaz vuelve a la entrada y muestra el aviso (como api.js).
  if (typeof window !== "undefined" && window.location) window.location.hash = "#/entrada";
}

// ---------------------------------------------------------------- almacenamiento

function leer() {
  try {
    return sessionStorage.getItem(LLAVE);
  } catch {
    return enMemoria;
  }
}

function guardar(valor) {
  enMemoria = valor;
  try {
    if (valor === null) sessionStorage.removeItem(LLAVE);
    else sessionStorage.setItem(LLAVE, valor);
  } catch {
    /* sin sessionStorage: queda en memoria */
  }
}

function leerReal() {
  let texto = realEnMemoria;
  try {
    texto = localStorage.getItem(LLAVE_REAL) ?? null;
  } catch {
    /* sin localStorage: lo de memoria */
  }
  if (!texto) return null;
  try {
    const s = JSON.parse(texto);
    // El vencimiento lo decide la API; esto solo evita mostrar una sesión ya vencida.
    return s && Date.parse(s.vence_en) > Date.now() ? s : null;
  } catch {
    return null;
  }
}

function guardarReal(sesion) {
  csrf = sesion?.csrf ?? null;
  const texto = sesion
    ? JSON.stringify({
        nombre: sesion.nombre,
        rol: sesion.rol,
        organizacion_id: sesion.organizacion_id,
        vence_en: sesion.vence_en,
        debe_crear_clave: sesion.debe_crear_clave === true,
      })
    : null;
  realEnMemoria = texto;
  try {
    if (texto === null) localStorage.removeItem(LLAVE_REAL);
    else localStorage.setItem(LLAVE_REAL, texto);
  } catch {
    /* sin localStorage: queda en memoria */
  }
}

// ---------------------------------------------------------------- sesión simulada

function personaGuardada() {
  const id = leer();
  return PERSONAS.find((p) => p.id === id) ?? null;
}

export function personasDisponibles() {
  return PERSONAS;
}

export function iniciarSesion(personaId) {
  if (!PERSONAS.some((p) => p.id === personaId)) return false;
  aviso = null;
  guardarReal(null);
  guardar(personaId);
  return true;
}

export function cabecerasDe(persona) {
  return {
    "X-Traza-Usuario": persona.usuarioId,
    "X-Traza-Organizacion": persona.organizacionId,
    "X-Traza-Rol": persona.rol,
  };
}

// ---------------------------------------------------------------- sesión real

export function sesionEsReal() {
  return leerReal() !== null;
}

async function enviar(ruta, cuerpoJson, cabeceras = {}) {
  // POST con credenciales a la API. Devuelve { respuesta, cuerpo } o null si no hubo red.
  let respuesta;
  try {
    respuesta = await fetch(API_BASE_URL + ruta, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json", ...cabeceras },
      credentials: "include",
      body: JSON.stringify(cuerpoJson),
    });
  } catch {
    return null;
  }
  let cuerpo = null;
  try {
    cuerpo = await respuesta.json();
  } catch {
    /* respuesta sin JSON (204, por ejemplo) */
  }
  return { respuesta, cuerpo };
}

function mensajeDe(cuerpo, porDefecto) {
  return typeof cuerpo?.detail === "string" ? cuerpo.detail : porDefecto;
}

export async function entrar({ tipo, identificador, clave }) {
  const r = await enviar(RUTA_SESION, { tipo, identificador, clave });
  if (r === null) return { ok: false, mensaje: SIN_CONEXION };
  if (!r.respuesta.ok) return { ok: false, mensaje: mensajeDe(r.cuerpo, "El servidor no pudo iniciar la sesión.") };
  aviso = null;
  guardar(null);
  guardarReal(r.cuerpo);
  return { ok: true };
}

// ---------------------------------------------------------------- enlace de un solo uso

export function tomarEnlaceDeLaUrl() {
  if (typeof window === "undefined") return null;
  const valor = (window.location?.hash ?? "").replace(/^#/, "").trim();
  if (!valor) return null;
  try {
    // Fuera de la barra y del historial: el enlace no queda a la vista ni se comparte copiando la URL.
    window.history?.replaceState?.(null, "", window.location.pathname + window.location.search);
  } catch {
    /* sin history: no pasa nada */
  }
  return valor;
}

export async function entrarConEnlace(valor) {
  const r = await enviar(RUTA_ENLACE, { enlace: String(valor ?? "") });
  if (r === null) return { ok: false, mensaje: SIN_CONEXION };
  if (!r.respuesta.ok) return { ok: false, mensaje: mensajeDe(r.cuerpo, "El servidor no pudo usar el enlace.") };
  aviso = null;
  guardar(null);
  guardarReal(r.cuerpo);
  return { ok: true, debeCrearClave: r.cuerpo?.debe_crear_clave === true };
}

export function debeCrearClave() {
  return leerReal()?.debe_crear_clave === true;
}

export async function crearClave(clave) {
  if (!sesionEsReal()) return { ok: false, mensaje: "No hay sesión. Abra de nuevo el enlace que le llegó." };
  const r = await enviar(RUTA_CLAVE, { clave: String(clave ?? "") }, csrf ? { "X-CSRF-Token": csrf } : {});
  if (r === null) return { ok: false, mensaje: SIN_CONEXION };
  if (r.respuesta.status === 401) {
    cerrarSesion(VENCIDA_ENLACE);
    irAEntrada();
    return { ok: false, mensaje: VENCIDA_ENLACE };
  }
  if (!r.respuesta.ok) return { ok: false, mensaje: mensajeDe(r.cuerpo, "El servidor no pudo crear la clave.") };
  const actual = leerReal();
  if (actual) guardarReal({ ...actual, csrf, debe_crear_clave: false });
  return { ok: true };
}

export async function reanudarSesion() {
  if (!sesionEsReal()) return;
  try {
    const respuesta = await fetch(API_BASE_URL + RUTA_SESION, {
      headers: { Accept: "application/json" },
      credentials: "include",
    });
    if (respuesta.status === 401) {
      cerrarSesion(VENCIDA);
      irAEntrada();
    } else if (respuesta.ok) {
      guardarReal(await respuesta.json());
    }
    // Un 5xx o una caída de red no cierran la sesión: se reintenta en la próxima carga.
  } catch {
    /* sin red: la sesión se conserva */
  }
}

function cerrarEnServidor(token) {
  // Sin esperar: la sesión local ya se olvidó. Si falla, la cookie vence sola a las 12 horas.
  return fetch(API_BASE_URL + `${RUTA_SESION}/cerrar`, {
    method: "POST",
    headers: token ? { "X-CSRF-Token": token } : {},
    credentials: "include",
  }).catch(() => {});
}

// ---------------------------------------------------------------- contrato común

export function sesionActual() {
  const real = leerReal();
  if (real) return { nombre: real.nombre, rol: real.rol, organizacion: null };
  const p = personaGuardada();
  return p ? { nombre: p.nombre, rol: p.rol, organizacion: p.organizacion } : null;
}

export function cerrarSesion(motivo = null) {
  // Sin motivo la persona dio Salir: se cierra también en el servidor. Con motivo, el
  // servidor ya la rechazó (401) y no hay nada que cerrar allá.
  if (sesionEsReal() && motivo === null) cerrarEnServidor(csrf);
  guardarReal(null);
  guardar(null);
  aviso = motivo;
}

export function tomarAviso() {
  const a = aviso;
  aviso = null;
  return a;
}

export function cabecerasDeSesion() {
  if (sesionEsReal()) return csrf ? { "X-CSRF-Token": csrf } : {};
  const p = personaGuardada();
  return p ? cabecerasDe(p) : {};
}

// Al cargar con una sesión real guardada, se confirma con la API y se recupera el CSRF.
if (typeof window !== "undefined" && sesionEsReal()) {
  reanudarSesion();
}
