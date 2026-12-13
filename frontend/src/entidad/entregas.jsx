// Entregas de la organización (marco del #14; estados y confirmación: #18 y #19).
import { TablaDeDatos } from "../comun/ui/tabla.jsx";
import { TEXTOS } from "./roles.js";

const columnas = [
  { clave: "estado", titulo: "Estado", tipo: "texto" },
  { clave: "jornada_id", titulo: "Jornada", tipo: "codigo" },
  { clave: "beneficiario_id", titulo: "Beneficiario", tipo: "codigo", ancho: true },
  { clave: "entregador_id", titulo: "Entregador", tipo: "codigo", ancho: true },
  { clave: "creado_en", titulo: "Creada el", tipo: "fechahora", ancho: true },
];

export default function Entregas() {
  return <TablaDeDatos titulo="Entregas" singular="Entrega" endpoint="/api/entregas/entregas" columnas={columnas} vacio={TEXTOS.vacio} />;
}
