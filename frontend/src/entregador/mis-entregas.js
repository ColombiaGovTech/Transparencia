// Página inicial del entregador: las entregas que le asignaron.
// Carril 3. La API solo devuelve las asignadas al entregador de la sesión.
import { montarTabla } from "../comun/tabla.js";

export const ruta = "mis-entregas";
export const titulo = "Mis entregas";
export const endpoint = "/api/entregas/entregas";

const columnas = [
  { clave: "estado", titulo: "Estado", tipo: "texto" },
  { clave: "jornada_id", titulo: "Jornada", tipo: "codigo", ancho: true },
  { clave: "beneficiario_id", titulo: "Beneficiario", tipo: "codigo" },
  { clave: "creado_en", titulo: "Asignada el", tipo: "fechahora" },
];

export function montar(contenedor, { senal }) {
  montarTabla(contenedor, {
    titulo,
    singular: "Entrega",
    endpoint,
    columnas,
    vacio: "Aquí aparecerán las entregas que te asignen en una jornada.",
    senal,
  });
}
