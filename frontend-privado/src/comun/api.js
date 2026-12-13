// Cliente de la API. Las áreas llaman solo a `obtener(ruta)`; no saben nada de la sesión.
// Rutas relativas: la interfaz y la API comparten dominio (ADR 0001), así que no hay CORS
// ni cookies de terceros. VITE_API_BASE_URL solo existe para apuntar a otra API en una prueba.
import { cabecerasDeSesion, cerrarSesion } from "./sesion.js";

const BASE = (import.meta.env?.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");
const ESPERA_MAXIMA_MS = 20000; // conexiones lentas: se espera, pero no para siempre

export class ErrorApi extends Error {
  constructor(mensaje, { estado = 0, codigo = "ERROR" } = {}) {
    super(mensaje);
    this.name = "ErrorApi";
    this.estado = estado; // código HTTP; 0 si no hubo respuesta
    this.codigo = codigo; // lo que se le muestra a la persona para reportar
  }
}

function textoDeDetalle(detalle) {
  if (typeof detalle === "string") return detalle;
  if (Array.isArray(detalle)) return detalle.map((d) => d?.msg ?? "").filter(Boolean).join(". ");
  return null;
}

export async function obtener(ruta, { signal } = {}) {
  const control = new AbortController();
  const temporizador = setTimeout(() => control.abort(new Error("espera")), ESPERA_MAXIMA_MS);
  const alAbortar = () => control.abort(signal.reason);
  signal?.addEventListener("abort", alAbortar);

  let respuesta;
  try {
    respuesta = await fetch(BASE + ruta, {
      headers: { Accept: "application/json", ...cabecerasDeSesion() },
      credentials: "same-origin",
      signal: control.signal,
    });
  } catch (e) {
    if (signal?.aborted) throw e; // la pantalla ya no lo espera
    const tardo = control.signal.aborted;
    throw new ErrorApi(
      tardo ? "El servidor tardó más de 20 segundos en responder." : "No hay conexión con el servidor.",
      { estado: 0, codigo: tardo ? "TIEMPO_AGOTADO" : "SIN_CONEXION" },
    );
  } finally {
    clearTimeout(temporizador);
    signal?.removeEventListener("abort", alAbortar);
  }

  if (!respuesta.ok) {
    let detalle = null;
    try {
      detalle = textoDeDetalle((await respuesta.json())?.detail);
    } catch {
      /* respuesta sin JSON */
    }
    if (respuesta.status === 401) {
      // El servidor rechazó la sesión: se cierra y la persona vuelve a la entrada.
      // (Una caída de red no pasa por aquí: eso es SIN_CONEXION y la sesión se conserva.)
      cerrarSesion("El servidor no aceptó la sesión. Entra de nuevo.");
      window.location.hash = "#/entrada";
    }
    throw new ErrorApi(detalle ?? "El servidor respondió con un error.", {
      estado: respuesta.status,
      codigo: `HTTP_${respuesta.status}`,
    });
  }

  try {
    return await respuesta.json();
  } catch {
    throw new ErrorApi("La respuesta del servidor no se pudo leer.", { estado: respuesta.status, codigo: "RESPUESTA_ILEGIBLE" });
  }
}
