// Área pública (carril 4): se ve sin sesión y solo lee rutas públicas de la API, sin credenciales.
// Solo describe el área (ver comerciante/area.js).
export default {
  id: "observatorio",
  titulo: "Observatorio",
  roles: [],
  publica: true,
  paginas: [{ ruta: "estado", titulo: "Estado de la API", endpoint: "/api/health", cargar: () => import("./estado.jsx") }],
};
