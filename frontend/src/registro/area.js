// Área pública del registro conversacional (issue #23, carril 4b). Se ve sin sesión: la usa
// quien todavía no tiene cuenta. Solo describe el área (ver comerciante/area.js).
export default {
  id: "registro",
  titulo: "Registro",
  roles: [],
  publica: true,
  soloSinSesion: true, // el marco no la ofrece a quien ya entró
  paginas: [
    {
      ruta: "inicio",
      titulo: "Soy un negocio afectado",
      endpoint: "/api/conversacion/aviso",
      cargar: () => import("./inicio.jsx"),
    },
    {
      ruta: "chat",
      titulo: "Registrarse por chat",
      endpoint: "/api/conversacion/aviso",
      cargar: () => import("./chat.jsx"),
    },
    {
      ruta: "seguir",
      titulo: "Seguir mi apoyo",
      endpoint: "/api/registro/seguimiento",
      cargar: () => import("./seguir.jsx"),
    },
  ],
};
