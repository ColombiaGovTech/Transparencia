// Registros de ayuda que importó la organización (carril 4). La API devuelve solo los de la
// organización de la sesión; sin importaciones, la pantalla lo dice.
import { TablaDeDatos } from "../comun/ui/tabla.jsx";

const columnas = [
  { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
  { clave: "tipo_apoyo", titulo: "Apoyo", tipo: "texto" },
  { clave: "ciudad", titulo: "Ciudad", tipo: "texto", ancho: true },
  { clave: "estado_entrega", titulo: "Estado", tipo: "texto", ancho: true },
  { clave: "monto_cop", titulo: "Monto (COP)", tipo: "pesos", decimales: 2 },
  { clave: "certeza", titulo: "Certeza", tipo: "proporcion", ancho: true },
  { clave: "archivo_origen", titulo: "Archivo de origen", tipo: "texto", ancho: true },
];

export default function RegistrosAyuda() {
  return (
    <TablaDeDatos
      titulo="Registros de ayuda"
      singular="Registro de ayuda"
      endpoint="/api/ingesta/registros-ayuda"
      columnas={columnas}
      vacio="Todavía no hay registros en esta área."
    />
  );
}
