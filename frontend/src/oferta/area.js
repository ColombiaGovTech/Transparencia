// Área de oferta (ADR 0016). El catálogo es la oferta institucional pública (pasos I7 y C5): se ve sin
// sesión y solo lee datos de las entidades con su fuente. "Oferta para mí" (paso A4) pide sesión de
// comerciante. Solo describe el área (ver comerciante/area.js).
export default {
  id: "oferta",
  titulo: "Oferta",
  roles: ["comerciante", "entidad", "admin", "consulta"],
  publica: true,
  paginas: [
    { ruta: "catalogo", titulo: "Oferta institucional", endpoint: "/api/oferta/ofertas", cargar: () => import("./catalogo.jsx") },
    { ruta: "para-mi", titulo: "Oferta para mí", endpoint: "/api/oferta/ofertas", roles: ["comerciante"], cargar: () => import("./para-mi.jsx") },
  ],
};
