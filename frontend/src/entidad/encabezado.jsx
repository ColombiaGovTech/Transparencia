// Encabezado del portal de la entidad: el común, con el antetítulo del área.
import { Encabezado as EncabezadoComun } from "../comun/ui/encabezado.jsx";

export function Encabezado({ antetitulo = "Portal de la entidad", ...props }) {
  return <EncabezadoComun antetitulo={antetitulo} {...props} />;
}
