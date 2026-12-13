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
import { API_BASE_URL } from "./entorno.js";
import { PERSONAS } from "./personas-ficticias.js";

export const ROTULO = "Sesión simulada, datos ficticios";

const LLAVE = "traza.sesion-simulada";
const LLAVE_REAL = "traza.sesion";
const RUTA_SESION = "/api/identidad/sesion";
let enMemoria = null; // respaldo si el navegador no deja usar sessionStorage
let realEnMemoria = null; // respaldo si el navegador no deja usar localStorage
let csrf = null; // token CSRF de la sesión real: solo en memoria, nunca en almacenamiento
let aviso = null;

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
    ? JSON.stringify({ nombre: sesion.nombre, rol: sesion.rol, organizacion_id: sesion.organizacion_id, vence_en: sesion.vence_en })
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

export async function entrar({ tipo, identificador, clave }) {
  let respuesta;
  try {
    respuesta = await fetch(API_BASE_URL + RUTA_SESION, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      credentials: "include",
      body: JSON.stringify({ tipo, identificador, clave }),
    });
  } catch {
    return { ok: false, mensaje: "No hay conexión con el servidor. Tus datos no se enviaron; intenta de nuevo." };
  }
  let cuerpo = null;
  try {
    cuerpo = await respuesta.json();
  } catch {
    /* respuesta sin JSON */
  }
  if (!respuesta.ok) {
    const detalle = typeof cuerpo?.detail === "string" ? cuerpo.detail : null;
    return { ok: false, mensaje: detalle ?? "El servidor no pudo iniciar la sesión." };
  }
  aviso = null;
  guardar(null);
  guardarReal(cuerpo);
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
      cerrarSesion("La sesión venció o se cerró en otro lugar. Entra de nuevo.");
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
