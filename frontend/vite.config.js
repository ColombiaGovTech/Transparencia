import path from "node:path";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const aqui = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // Los tokens y las fuentes de TRAZA viven en docs/diseno/ (una sola fuente para todo el
    // repositorio); el servidor de desarrollo puede leerlos fuera de frontend/.
    fs: { allow: [path.resolve(aqui, "..")] },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    target: "es2020", // celulares de gama baja
  },
});
