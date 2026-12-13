// Jornadas de la organización (marco del #14; crearlas es del #18).
import { TablaDeDatos } from "../comun/ui/tabla.jsx";
import { TEXTOS } from "./roles.js";

const columnas = [
  { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
  { clave: "nombre", titulo: "Jornada", tipo: "texto" },
  { clave: "zona_codigo", titulo: "Zona", tipo: "texto" },
  { clave: "programa_id", titulo: "Programa", tipo: "codigo", ancho: true },
  { clave: "creado_en", titulo: "Creada el", tipo: "fechahora", ancho: true },
];

export default function Jornadas() {
  return <TablaDeDatos titulo="Jornadas" singular="Jornada" endpoint="/api/entregas/jornadas" columnas={columnas} vacio={TEXTOS.vacio} />;
}
