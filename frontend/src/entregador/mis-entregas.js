// Página inicial del entregador: lo que tiene que entregar, en el orden en que lo recorre.
// Carril 3 (#18). La API devuelve solo las entregas asignadas al entregador de la sesión, con
// jornada, apoyo y nombre del negocio; nunca puntajes ni datos de la persona.
import { montarTabla } from "../comun/tabla.js";

export const ruta = "mis-entregas";
export const titulo = "Mis entregas";
export const endpoint = "/api/entregas/mis-entregas";

// La primera fila es la que sigue; luego las pendientes y al final las ya entregadas.
const columnas = [
  { clave: "situacion", titulo: "Situación", tipo: "texto" },
  { clave: "negocio", titulo: "Negocio", tipo: "texto" },
  { clave: "apoyo", titulo: "Apoyo", tipo: "texto" },
  { clave: "estado", titulo: "Estado", tipo: "texto", ancho: true },
  { clave: "jornada", titulo: "Jornada", tipo: "texto", ancho: true },
  { clave: "fecha", titulo: "Fecha", tipo: "fecha", ancho: true },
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
