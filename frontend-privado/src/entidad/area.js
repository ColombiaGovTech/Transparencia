// Área de la entidad: alcaldía, fundación, empresa o veedor (carril 4).
// Los dos roles de la entidad (analista y administrador) comparten área.
import * as registrosAyuda from "./registros-ayuda.js";

export default {
  id: "entidad",
  titulo: "Entidad",
  roles: ["entidad", "admin"],
  paginas: [registrosAyuda],
};
