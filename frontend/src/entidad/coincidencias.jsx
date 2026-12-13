// Coincidencias (marco del #14; la revisión completa es del #16). Muestra las señales de
// registros ciudadanos: solo la clase ("posible duplicado" o "posible complemento"), la señal y
// el identificador para tomar el registro. Ningún dato personal.
import { TablaDeDatos } from "../comun/ui/tabla.jsx";
import { TEXTOS } from "./roles.js";

const columnas = [
  { clave: "clase", titulo: "Clase", tipo: "texto" },
  { clave: "senal", titulo: "Señal", tipo: "texto" },
  { clave: "registro_ciudadano_id", titulo: "Registro ciudadano", tipo: "codigo" },
];

export default function Coincidencias() {
  return (
    <TablaDeDatos
      titulo="Coincidencias"
      singular="Coincidencia"
      endpoint="/api/conciliacion/senales-registro-ciudadano"
      columnas={columnas}
      vacio={TEXTOS.vacio}
      codigoDe={(f) => f.registro_ciudadano_id}
    />
  );
}
