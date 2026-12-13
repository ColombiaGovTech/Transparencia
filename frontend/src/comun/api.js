// Cliente de la API. Las áreas llaman solo a `obtener(ruta)`; no saben nada de la sesión.
//
// La interfaz y la API están en sitios distintos (Cloudflare Pages y la VPS), así que cada
// llamada usa la dirección absoluta API_BASE_URL y viaja con CORS. Las rutas privadas envían
// `credentials: "include"` y las cabeceras de la sesión; la API las acepta solo para los
// orígenes de `cors.allowedOrigins`. Las rutas públicas (`publico: true`) no envían ni
// credenciales ni cabeceras de sesión.
import { API_BASE_URL } from "./entorno.js";
import { cabecerasDeSesion, cerrarSesion } from "./sesion.js";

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

export async function obtener(ruta, { signal, publico = false } = {}) {
  const control = new AbortController();
  const temporizador = setTimeout(() => control.abort(new Error("espera")), ESPERA_MAXIMA_MS);
  const alAbortar = () => control.abort(signal.reason);
  signal?.addEventListener("abort", alAbortar);

  let respuesta;
  try {
    respuesta = await fetch(API_BASE_URL + ruta, {
      headers: { Accept: "application/json", ...(publico ? {} : cabecerasDeSesion()) },
      credentials: publico ? "omit" : "include",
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
    if (respuesta.status === 401 && !publico) {
      // El servidor rechazó la sesión: se cierra y la persona vuelve a la entrada.
      // (Una caída de red no pasa por aquí: eso es SIN_CONEXION y la sesión se conserva.)
      cerrarSesion("Su sesión venció. Inicie sesión de nuevo."); // #14 CL-2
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

export async function enviar(ruta, { metodo = "POST", cuerpo, cabeceras = {}, publico = false, signal } = {}) {
  const control = new AbortController();
  const temporizador = setTimeout(() => control.abort(new Error("espera")), ESPERA_MAXIMA_MS);
  const alAbortar = () => control.abort(signal.reason);
  signal?.addEventListener("abort", alAbortar);

  const esFormData = typeof FormData !== "undefined" && cuerpo instanceof FormData;
  const headers = {
    Accept: "application/json",
    ...(esFormData || cuerpo === undefined ? {} : { "Content-Type": "application/json" }),
    ...(publico ? {} : cabecerasDeSesion()),
    ...cabeceras,
  };

  let respuesta;
  try {
    respuesta = await fetch(API_BASE_URL + ruta, {
      method: metodo,
      headers,
      body: cuerpo === undefined ? undefined : esFormData ? cuerpo : JSON.stringify(cuerpo),
      credentials: publico ? "omit" : "include",
      signal: control.signal,
    });
  } catch (e) {
    if (signal?.aborted) throw e;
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
    if (respuesta.status === 401 && !publico) {
      cerrarSesion("Su sesión venció. Inicie sesión de nuevo.");
      window.location.hash = "#/entrada";
    }
    throw new ErrorApi(detalle ?? "El servidor respondió con un error.", {
      estado: respuesta.status,
      codigo: `HTTP_${respuesta.status}`,
    });
  }

  if (respuesta.status === 204) return null;
  try {
    return await respuesta.json();
  } catch {
    return null;
  }
}
