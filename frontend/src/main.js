// El ambiente se resuelve en runtime según el dominio de Cloudflare Pages:
//   staging.<proyecto>.pages.dev -> staging
//   <proyecto>.pages.dev         -> production
//   localhost                    -> local
// VITE_APP_ENV permite forzarlo en un build manual.
const hostname = window.location.hostname;

function detectEnvironment() {
  if (import.meta.env.VITE_APP_ENV) return import.meta.env.VITE_APP_ENV;
  if (hostname === "localhost" || hostname === "127.0.0.1") return "local";
  if (hostname.startsWith("staging.")) return "staging";
  return "production";
}

const environment = detectEnvironment();

const target = document.querySelector("#environment span");
if (target) {
  target.textContent = environment;
}

document.title = `Colombia GovTech (${environment})`;
