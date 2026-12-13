// Sesión de la interfaz privada. ESTE ES EL ÚNICO ARCHIVO QUE SABE CÓMO SE AUTENTICA.
//
// Hoy es una sesión SIMULADA: la persona escoge un usuario ficticio de la semilla y
// el cliente envía sus claims en tres cabeceras X-Traza-* (ver README, "Sesión
// simulada"). Solo funciona con datos ficticios; la API la rechaza en producción
// con PostgreSQL.
//
// Contrato que usan el resto de los archivos (el issue #12 lo conserva y cambia
// lo de adentro por cookies de sesión reales; las áreas no se tocan):
//
//   sesionActual()              -> { nombre, rol, organizacion } | null
//   cabecerasDeSesion()         -> cabeceras que api.js agrega a cada llamada
//   cerrarSesion(motivo?)       -> olvida la sesión
//   tomarAviso()                -> motivo del último cierre forzado, una sola vez
//   (solo simulada) personasDisponibles(), iniciarSesion(id), cabecerasDe(persona)
import { PERSONAS } from "./personas-ficticias.js";

export const ROTULO = "Sesión simulada, datos ficticios";

const LLAVE = "traza.sesion-simulada";
let enMemoria = null; // respaldo si el navegador no deja usar sessionStorage
let aviso = null;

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

function personaGuardada() {
  const id = leer();
  return PERSONAS.find((p) => p.id === id) ?? null;
}

export function personasDisponibles() {
  return PERSONAS;
}

export function sesionActual() {
  const p = personaGuardada();
  return p ? { nombre: p.nombre, rol: p.rol, organizacion: p.organizacion } : null;
}

export function iniciarSesion(personaId) {
  if (!PERSONAS.some((p) => p.id === personaId)) return false;
  aviso = null;
  guardar(personaId);
  return true;
}

export function cerrarSesion(motivo = null) {
  guardar(null);
  aviso = motivo;
}

export function tomarAviso() {
  const a = aviso;
  aviso = null;
  return a;
}

export function cabecerasDe(persona) {
  return {
    "X-Traza-Usuario": persona.usuarioId,
    "X-Traza-Organizacion": persona.organizacionId,
    "X-Traza-Rol": persona.rol,
  };
}

export function cabecerasDeSesion() {
  const p = personaGuardada();
  return p ? cabecerasDe(p) : {};
}
