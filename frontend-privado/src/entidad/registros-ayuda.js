// Página inicial de la entidad: los registros de ayuda que importó su organización.
// Carril 4. La API devuelve solo los de la organización de la sesión; sin importaciones
// todavía, el resultado es vacío y la pantalla lo dice.
import { montarTabla } from "../comun/tabla.js";

export const ruta = "registros-ayuda";
export const titulo = "Registros de ayuda";
export const endpoint = "/api/ingesta/registros-ayuda";

const columnas = [
  { clave: "fecha", titulo: "Fecha", tipo: "fecha" },
  { clave: "tipo_apoyo", titulo: "Apoyo", tipo: "texto" },
  { clave: "ciudad", titulo: "Ciudad", tipo: "texto", ancho: true },
  { clave: "estado_entrega", titulo: "Estado", tipo: "texto", ancho: true },
  { clave: "monto_cop", titulo: "Monto (COP)", tipo: "pesos", decimales: 2 },
  { clave: "certeza", titulo: "Certeza", tipo: "proporcion", ancho: true },
  { clave: "archivo_origen", titulo: "Archivo de origen", tipo: "texto", ancho: true },
];

export function montar(contenedor, { senal }) {
  montarTabla(contenedor, {
    titulo,
    singular: "Registro de ayuda",
    endpoint,
    columnas,
    vacio: "Aquí aparecerán los registros de ayuda cuando tu entidad importe un archivo.",
    senal,
  });
}
