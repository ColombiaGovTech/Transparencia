// Área pública (carril 4): se ve sin sesión y solo lee rutas públicas de la API, sin credenciales.
// Solo describe el área (ver comerciante/area.js). Las cifras son agregados con k de 5 o más,
// calculados en la API (ADR 0008); el navegador no calcula ni recibe cifras individuales.
export default {
  id: "observatorio",
  titulo: "Observatorio",
  roles: [],
  publica: true,
  paginas: [
    { ruta: "cifras", titulo: "Inicio", endpoint: "/api/observatorio/cifras", cargar: () => import("./cifras.jsx") },
    // Denuncia de irregularidades (demostración: no guarda ni envía nada). Se llega desde el botón del inicio.
    { ruta: "denuncia", titulo: "Denunciar una irregularidad", endpoint: "/api/health", enMenu: false, cargar: () => import("./denuncia.jsx") },
    { ruta: "estado", titulo: "Estado de la API", endpoint: "/api/health", enMenu: false, cargar: () => import("./estado.jsx") }, // técnica: la dirección funciona, el menú no la ofrece
  ],
};
