// Página inicial del entregador: las entregas que le asignaron.
// Carril 3. La API solo devuelve las asignadas al entregador de la sesión.
import { TablaDeDatos } from "../comun/ui/tabla.jsx";

const columnas = [
  { clave: "estado", titulo: "Estado", tipo: "texto" },
  { clave: "jornada_id", titulo: "Jornada", tipo: "codigo", ancho: true },
  { clave: "beneficiario_id", titulo: "Beneficiario", tipo: "codigo" },
  { clave: "creado_en", titulo: "Asignada el", tipo: "fechahora" },
];

export default function MisEntregas() {
  return (
    <TablaDeDatos
      titulo="Mis entregas"
      singular="Entrega"
      endpoint="/api/entregas/entregas"
      columnas={columnas}
      vacio="Aquí aparecerán las entregas que le asignen en una jornada."
    />
  );
}
