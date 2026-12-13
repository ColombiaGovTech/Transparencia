// Cliente del chat de registro (issue #23). Sin sesión ni credenciales: la persona todavía no
// tiene cuenta. El identificador de la conversación va en la cabecera X-Traza-Conversacion,
// nunca en la dirección. Cada mensaje lleva su clave de idempotencia: reintentar no lo duplica.
import { API_BASE_URL } from "../comun/entorno.js";

const BASE = "/api/conversacion";
const ESPERA_MAXIMA_MS = 45000; // la transcripción y la extracción pueden tardar en red lenta

export class ErrorDelChat extends Error {
  constructor(mensaje, estado = 0) {
    super(mensaje);
    this.estado = estado; // 0: no hubo respuesta
  }
}

export const nuevaClave = () =>
  globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;

async function llamar(ruta, { metodo = "POST", conversacion, cuerpo, formulario, tipo, clave } = {}) {
  const cabeceras = { Accept: "application/json" };
  if (conversacion) cabeceras["X-Traza-Conversacion"] = conversacion;
  if (clave) cabeceras["Idempotency-Key"] = clave;
  if (cuerpo !== undefined) cabeceras["Content-Type"] = "application/json";
  if (tipo) cabeceras["Content-Type"] = tipo;
  const control = new AbortController();
  const tiempo = setTimeout(() => control.abort(), ESPERA_MAXIMA_MS);
  let respuesta;
  try {
    respuesta = await fetch(API_BASE_URL + BASE + ruta, {
      method: metodo,
      headers: cabeceras,
      credentials: "omit",
      body: formulario ?? (cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined),
      signal: control.signal,
    });
  } catch {
    throw new ErrorDelChat("No pudimos conectar con el servidor. Intente de nuevo.");
  } finally {
    clearTimeout(tiempo);
  }
  let datos = null;
  try {
    datos = await respuesta.json();
  } catch {
    /* sin cuerpo */
  }
  if (!respuesta.ok) {
    const detalle = typeof datos?.detail === "string" ? datos.detail : "El servidor no pudo responder. Intente de nuevo.";
    throw new ErrorDelChat(detalle, respuesta.status);
  }
  return datos;
}

export const pedirAviso = () => llamar("/aviso", { metodo: "GET" });
export const abrir = () => llamar("/conversaciones", { cuerpo: { canal: "chat" } });
export const responderAviso = (conversacion, acepta) => llamar("/aviso", { conversacion, cuerpo: { acepta } });
export const enviarTexto = (conversacion, texto, clave) => llamar("/mensajes", { conversacion, cuerpo: { texto }, clave });
export const corregir = (conversacion, campo, valor) => llamar("/campos", { conversacion, cuerpo: { campo, valor } });
export const confirmar = (conversacion, clave) => llamar("/confirmacion", { conversacion, cuerpo: { acepta_tratamiento: true }, clave });

// El audio va como cuerpo crudo con su tipo: la API lo lee en memoria, sin archivo temporal.
export function enviarAudio(conversacion, blob, clave) {
  const tipo = (blob.type || "audio/webm").split(";")[0];
  return llamar("/audio", { conversacion, formulario: blob, tipo, clave });
}

export const formularioWeb = () => `${API_BASE_URL}/api/registro/web`;
