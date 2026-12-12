// La UI se sirve desde Cloudflare Pages y consume la API de la VPS.
// Se puede sobreescribir en build con VITE_API_BASE_URL.
const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ?? "https://api.arkoiot.com"
).replace(/\/+$/, "");

const hostname = window.location.hostname;

function detectEnvironment() {
  if (import.meta.env.VITE_APP_ENV) return import.meta.env.VITE_APP_ENV;
  if (hostname === "localhost" || hostname === "127.0.0.1") return "local";
  if (hostname.startsWith("staging.")) return "staging";
  return "production";
}

const uiEnvironment = detectEnvironment();
const environmentTarget = document.querySelector("#environment span");
if (environmentTarget) {
  environmentTarget.textContent = uiEnvironment;
}

document.title = `Colombia GovTech (${uiEnvironment})`;

const apiUrlTarget = document.querySelector("#api-url");
if (apiUrlTarget) {
  apiUrlTarget.textContent = API_BASE_URL.replace(/^https?:\/\//, "");
}

const statusEl = document.querySelector("#api-status");
const greetingEl = document.querySelector("#api-greeting");
const apiEnvironmentEl = document.querySelector("#api-environment");
const serviceEl = document.querySelector("#api-service");
const featuresEl = document.querySelector("#api-features");
const errorEl = document.querySelector("#api-error");

async function getJson(path) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: { Accept: "application/json" },
  });

  if (!response.ok) {
    throw new Error(`${path} respondió HTTP ${response.status}`);
  }

  return response.json();
}

async function loadApiData() {
  try {
    const [health, hello] = await Promise.all([
      getJson("/api/health"),
      getJson("/api/hello"),
    ]);

    if (statusEl) statusEl.textContent = `OK · ${health.status}`;
    if (greetingEl) greetingEl.textContent = hello.message ?? "—";
    if (apiEnvironmentEl) apiEnvironmentEl.textContent = hello.environment ?? "—";
    if (serviceEl) serviceEl.textContent = health.service ?? "—";
    if (featuresEl) {
      featuresEl.textContent = JSON.stringify(hello.features ?? {}, null, 2);
    }
    if (errorEl) errorEl.hidden = true;
  } catch (error) {
    if (statusEl) statusEl.textContent = "Error";
    if (errorEl) {
      errorEl.hidden = false;
      errorEl.textContent = `No se pudo consumir ${API_BASE_URL}: ${error.message}`;
    }
  }
}

loadApiData();
