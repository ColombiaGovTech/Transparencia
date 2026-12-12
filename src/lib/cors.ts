import { getConfig } from "./config";

/**
 * Orígenes permitidos por CORS. Se leen de appsettings.json
 * (`cors.allowedOrigins`) para poder cambiarlos sin recompilar.
 */
export function getAllowedOrigins(): string[] {
  const config = getConfig();
  const raw = (config.cors as { allowedOrigins?: unknown } | undefined)
    ?.allowedOrigins;

  if (Array.isArray(raw)) {
    return raw.filter((origin): origin is string => typeof origin === "string");
  }

  if (typeof raw === "string") {
    return raw
      .split(",")
      .map((origin) => origin.trim())
      .filter(Boolean);
  }

  return [];
}

export function corsHeaders(request: Request): Headers {
  const headers = new Headers();
  const origin = request.headers.get("origin");
  const allowed = getAllowedOrigins();

  if (allowed.includes("*")) {
    headers.set("Access-Control-Allow-Origin", "*");
  } else if (origin && allowed.includes(origin)) {
    headers.set("Access-Control-Allow-Origin", origin);
    headers.set("Access-Control-Allow-Credentials", "true");
    headers.append("Vary", "Origin");
  }

  headers.set(
    "Access-Control-Allow-Methods",
    "GET,POST,PUT,PATCH,DELETE,OPTIONS",
  );
  headers.set(
    "Access-Control-Allow-Headers",
    request.headers.get("access-control-request-headers") ??
      "Content-Type, Authorization",
  );
  headers.set("Access-Control-Max-Age", "86400");

  return headers;
}
