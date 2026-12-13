// Área de la entidad: alcaldía, fundación, empresa o veedor (carril 4). Solo describe el área
// (ver comerciante/area.js). El portal completo lo trae el issue #14.
export default {
  id: "entidad",
  titulo: "Entidad",
  roles: ["entidad", "admin", "consulta"],
  paginas: [
    { ruta: "registros-ayuda", titulo: "Registros de ayuda", endpoint: "/api/ingesta/registros-ayuda", cargar: () => import("./registros-ayuda.jsx") },
  ],
};
