import fs from "node:fs";
import path from "node:path";

export type AppSettings = {
  environment: string;
  appName: string;
  greeting: string;
  features?: Record<string, boolean>;
  cors?: { allowedOrigins?: string[] | string };
  database?: { url?: string };
  [key: string]: unknown;
};

type CacheEntry = {
  mtimeMs: number;
  data: AppSettings;
};

let cache: CacheEntry | null = null;

function settingsPath(): string {
  return (
    process.env.APPSETTINGS_PATH ??
    path.join(process.cwd(), "appsettings.json")
  );
}

/**
 * Lee appsettings.json en cada petición. Si el archivo cambia (mtime), se
 * vuelve a cargar: así los valores se pueden actualizar en caliente sin
 * reiniciar el servicio.
 */
export function getConfig(): AppSettings {
  const file = settingsPath();

  try {
    const { mtimeMs } = fs.statSync(/* turbopackIgnore: true */ file);

    if (!cache || cache.mtimeMs !== mtimeMs) {
      const parsed = JSON.parse(
        fs.readFileSync(/* turbopackIgnore: true */ file, "utf8"),
      ) as Partial<AppSettings>;
      cache = {
        mtimeMs,
        data: {
          environment: process.env.NODE_ENV ?? "local",
          appName: "Transparencia API",
          greeting: "Hello World Colombia GovTech",
          ...parsed,
        },
      };
    }

    return cache.data;
  } catch (error) {
    // En producción el archivo es obligatorio: fallar explícitamente es mejor
    // que servir una configuración incompleta.
    if (process.env.APPSETTINGS_PATH) {
      throw new Error(
        `No se pudo leer appsettings.json en ${file}: ${(error as Error).message}`,
      );
    }

    return {
      environment: "local",
      appName: "Transparencia API",
      greeting: "Hello World Colombia GovTech",
    };
  }
}
