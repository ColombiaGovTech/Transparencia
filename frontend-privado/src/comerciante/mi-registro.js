// Página inicial del comerciante: su propio registro de beneficiario.
// Carril 3. La API solo le entrega el suyo (regla de acceso del comerciante).
import { montarTabla } from "../comun/tabla.js";

export const ruta = "mi-registro";
export const titulo = "Mi registro";
export const endpoint = "/api/identidad/beneficiarios";

const columnas = [
  { clave: "id", titulo: "Código", tipo: "codigo" },
  { clave: "creado_en", titulo: "Registrado el", tipo: "fechahora" },
];

export function montar(contenedor, { senal }) {
  montarTabla(contenedor, {
    titulo,
    singular: "Registro de beneficiario",
    endpoint,
    columnas,
    vacio: "Aquí aparecerá tu registro cuando una entidad o el formulario de registro lo cree.",
    senal,
  });
}
