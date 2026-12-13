// Área pública (carril 4): se ve sin sesión y solo lee rutas públicas de la API, sin credenciales.
// Agrega páginas en `paginas`; cada una es un módulo con { ruta, titulo, endpoint, montar }.
import * as estado from "./estado.js";

export default {
  id: "observatorio",
  titulo: "Observatorio",
  roles: [],
  publica: true,
  paginas: [estado],
};
