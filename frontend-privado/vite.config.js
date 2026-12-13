import { defineConfig } from "vite";

// La interfaz privada y la API comparten dominio (ADR 0001): en producción Nginx
// sirve dist/ y reenvía /api, así que el cliente llama siempre a rutas relativas.
// En desarrollo el proxy reproduce esa topología. Otra API: API_DEV_URL=http://127.0.0.1:5001
const api = process.env.API_DEV_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  build: {
    outDir: "dist",
    emptyOutDir: true,
    target: "es2020",
  },
  server: {
    proxy: { "/api": { target: api, changeOrigin: false } },
  },
  preview: {
    proxy: { "/api": { target: api, changeOrigin: false } },
  },
});
