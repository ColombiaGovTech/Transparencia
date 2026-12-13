// Lógica del observatorio sin React ni navegador, para probarla en Node (scripts/probar-observatorio.mjs).
// Las cifras llegan de la API ya con la supresión aplicada: un número, "menos de 5" o "reservado".
// Aquí solo se nombran y se clasifican; nunca se suman celdas ni se deduce una cifra protegida.
import { formatearNumero } from "../comun/formato.js";

export const METRICAS = [
  { clave: "negocios_registrados", titulo: "Negocios registrados" },
  { clave: "personas_registradas", titulo: "Personas registradas" },
  { clave: "personas_atendidas", titulo: "Personas atendidas" },
  { clave: "entregas_programadas", titulo: "Entregas programadas" },
  { clave: "entregas_reportadas", titulo: "Entregas reportadas como entregadas" },
  { clave: "entregas_confirmadas", titulo: "Entregas confirmadas por el beneficiario" },
];
export const METRICAS_DE_ENTREGA = METRICAS.slice(3);

export const DATO_PROTEGIDO = "Dato protegido";
export const EXPLICACION_PROTEGIDO = "Se oculta para que no se pueda deducir una cifra de menos de 5 personas.";
export const SIN_ACTUALIZAR = "No se pudo actualizar. Se muestran las cifras del corte anterior."; // #20 CL-2

// Clases de gris con cortes escritos (lineamientos, "Mapas y gráficos"). Ninguna cifra publicada
// está entre 1 y 4, así que la primera clase con datos empieza en 5.
export const CLASES = [
  { desde: 0, hasta: 0, etiqueta: "0", relleno: "#f2f2f2" },
  { desde: 5, hasta: 9, etiqueta: "5 a 9", relleno: "#d2d4d4" },
  { desde: 10, hasta: 19, etiqueta: "10 a 19", relleno: "#a3a7a7" },
  { desde: 20, hasta: Infinity, etiqueta: "20 o más", relleno: "#555959" },
];

export const esNumero = (v) => typeof v === "number" && Number.isFinite(v);

export function textoDeCifra(valor) {
  if (esNumero(valor)) return formatearNumero(valor);
  if (valor === "reservado") return DATO_PROTEGIDO;
  if (typeof valor === "string" && valor.trim()) return valor; // "menos de 5"
  return "sin dato";
}

// Tipo de celda para el mapa y la tabla: "numero", "menos" (supresión primaria), "protegido" o "sin-dato".
export function tipoDeCifra(valor) {
  if (esNumero(valor)) return "numero";
  if (valor === "reservado") return "protegido";
  if (typeof valor === "string" && valor.startsWith("menos de")) return "menos";
  return "sin-dato";
}

export function claseDe(valor) {
  if (!esNumero(valor)) return null;
  return CLASES.find((c) => valor >= c.desde && valor <= c.hasta) ?? null;
}

export function ciudadesDe(corte) {
  return [...new Set((corte?.datos ?? []).map((z) => z.ciudad))].sort((a, b) => a.localeCompare(b, "es"));
}

export function zonasDe(corte, ciudad) {
  return (corte?.datos ?? []).filter((z) => z.ciudad === ciudad).sort((a, b) => a.zona_codigo.localeCompare(b.zona_codigo));
}

export function totalDe(corte, ciudad) {
  return (corte?.ciudades ?? []).find((c) => c.ciudad === ciudad) ?? null;
}

// Título que concluye, solo con cifras publicadas por la API (nada calculado aquí).
export function titularDe(corte, ciudad) {
  const total = totalDe(corte, ciudad);
  const confirmadas = total?.entregas_confirmadas;
  if (esNumero(confirmadas)) {
    return `${formatearNumero(confirmadas)} ${confirmadas === 1 ? "entrega confirmada" : "entregas confirmadas"} por los beneficiarios en ${ciudad}`;
  }
  return `Entregas en ${ciudad}: la cifra de confirmadas está protegida en este corte`;
}
