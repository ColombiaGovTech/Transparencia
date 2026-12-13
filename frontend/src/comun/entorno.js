// Dirección de la API y entorno de esta interfaz. La interfaz se sirve desde Cloudflare Pages
// y llama a la API de la VPS con una dirección absoluta; VITE_API_BASE_URL la cambia en el build
// (ver frontend/.env.example). VITE_APP_ENV fuerza el nombre del entorno.
// Los `?.` dejan que `npm run probar` cargue las áreas en Node, donde no hay Vite ni navegador.
const variables = import.meta.env ?? {};

export const API_BASE_URL = (variables.VITE_API_BASE_URL ?? "https://api.arkoiot.com").replace(/\/+$/, "");

function detectarEntorno() {
  if (variables.VITE_APP_ENV) return variables.VITE_APP_ENV;
  const host = globalThis.location?.hostname ?? "";
  if (host === "localhost" || host === "127.0.0.1") return "local";
  if (host.startsWith("staging.")) return "staging";
  return "production";
}

export const ENTORNO = detectarEntorno();
