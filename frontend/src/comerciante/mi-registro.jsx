// Página inicial del comerciante: su propio registro de beneficiario.
// Carril 3. La API solo le entrega el suyo (regla de acceso del comerciante).
import { TablaDeDatos } from "../comun/ui/tabla.jsx";

const columnas = [
  { clave: "id", titulo: "Código", tipo: "codigo" },
  { clave: "creado_en", titulo: "Registrado el", tipo: "fechahora" },
];

export default function MiRegistro() {
  return (
    <TablaDeDatos
      titulo="Mi registro"
      singular="Registro de beneficiario"
      endpoint="/api/identidad/beneficiarios"
      columnas={columnas}
      vacio="Aquí aparecerá su registro cuando una entidad o el formulario de registro lo cree."
    />
  );
}
