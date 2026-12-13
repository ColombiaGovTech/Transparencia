// Área del comerciante (carril 3). Agrega páginas en `paginas`; cada una es un módulo
// con { ruta, titulo, endpoint, montar(contenedor, { senal }) }.
import * as miRegistro from "./mi-registro.js";

export default {
  id: "comerciante",
  titulo: "Comerciante",
  roles: ["comerciante"],
  paginas: [miRegistro],
};
