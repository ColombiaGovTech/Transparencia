// Área de oferta (ADR 0016). "Oferta para mí" es el paso A4 del comerciante; el catálogo reúne la
// oferta institucional con fuente y fecha. Solo describe el área (ver comerciante/area.js).
export default {
  id: "oferta",
  titulo: "Oferta",
  roles: ["comerciante", "entidad", "admin", "consulta"],
  paginas: [
    { ruta: "para-mi", titulo: "Oferta para mí", endpoint: "/api/oferta/ofertas", roles: ["comerciante"], cargar: () => import("./para-mi.jsx") },
    { ruta: "catalogo", titulo: "Catálogo de oferta", endpoint: "/api/oferta/ofertas", cargar: () => import("./catalogo.jsx") },
  ],
};
