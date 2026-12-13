// Cliente de Don Dato (ADR 0015). En las áreas públicas (observatorio, registro) las llamadas van
// sin sesión ni credenciales; en el área del comerciante, con su sesión.
import { enviar, obtener, ErrorApi } from "../comun/api.js";
import { API_BASE_URL } from "../comun/entorno.js";
import { cabecerasDeSesion } from "../comun/sesion.js";

const BASE = "/api/asistente";
const ESPERA_VOZ_MS = 45000; // la transcripción puede tardar en red lenta

export const bienvenida = (pantalla, publico) =>
  obtener(`${BASE}/bienvenida?pantalla=${encodeURIComponent(pantalla)}`, { publico });

export const preguntar = (pantalla, texto, publico) => enviar(`${BASE}/preguntar`, { cuerpo: { pantalla, texto }, publico });

// La nota de voz va como cuerpo crudo con su tipo: la API la lee en memoria, sin archivo temporal.
export async function transcribir(blob, publico) {
  const control = new AbortController();
  const tiempo = setTimeout(() => control.abort(), ESPERA_VOZ_MS);
  try {
    const r = await fetch(API_BASE_URL + `${BASE}/voz`, {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": (blob.type || "audio/webm").split(";")[0], ...(publico ? {} : cabecerasDeSesion()) },
      body: blob,
      credentials: publico ? "omit" : "include",
      signal: control.signal,
    });
    const cuerpo = await r.json().catch(() => ({}));
    if (!r.ok) throw new ErrorApi(typeof cuerpo.detail === "string" ? cuerpo.detail : "No pudimos convertir su voz en texto. Escriba su pregunta.", { estado: r.status });
    return cuerpo.texto ?? "";
  } catch (e) {
    if (e instanceof ErrorApi) throw e;
    throw new ErrorApi("No hay conexión con el servidor. Escriba su pregunta.", { estado: 0 });
  } finally {
    clearTimeout(tiempo);
  }
}

// Voz de Don Dato (Azure, hombre, español de Colombia): la API recibe solo la pantalla y el tema,
// y devuelve el audio del texto curado. Nada de la persona sale hacia el proveedor.
export async function audioDe(pantalla, tema, publico) {
  const r = await fetch(API_BASE_URL + `${BASE}/hablar`, {
    method: "POST",
    headers: { Accept: "audio/mpeg", "Content-Type": "application/json", ...(publico ? {} : cabecerasDeSesion()) },
    body: JSON.stringify({ pantalla, tema: tema ?? null }),
    credentials: publico ? "omit" : "include",
  });
  if (!r.ok) throw new ErrorApi("Sin voz de Don Dato", { estado: r.status });
  return r.blob();
}

// Áreas donde Don Dato aparece (flujo: negocio afectado y ciudadanía). Nunca en las pantallas del
// entregador ni en las de trabajo de la entidad.
const AREAS = { observatorio: true, registro: true, comerciante: false };

export function dondeAparece(areaId, paginaId) {
  if (!(areaId in AREAS) || !paginaId) return null;
  return { pantalla: `${areaId}/${paginaId}`, publico: AREAS[areaId] };
}
