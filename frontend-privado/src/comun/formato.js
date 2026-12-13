// Formato colombiano de cifras y fechas (REGLAS-DISENO-ZENDA §2 y §11).
// No usa Intl a propósito: el resultado no depende del navegador ni del idioma
// del celular, y los celulares de gama baja a veces traen datos de idioma parciales.

export const SIN_DATO = "sin dato";

const ZONA_BOGOTA_MS = -5 * 60 * 60 * 1000; // UTC-5 todo el año, sin horario de verano

// 1234567.5 con 2 decimales -> "1.234.567,50". Miles con punto, decimales con coma.
// Muestra siempre los decimales indicados, completando con ceros. Si el dato trae
// más decimales de los que la columna declara, esta función los redondea para
// mostrarlo; el valor crudo queda intacto en la respuesta de la API.
export function formatearNumero(valor, decimales = 0) {
  const n = Number(valor);
  if (!Number.isFinite(n)) return SIN_DATO;
  const [entera, fraccion] = Math.abs(n).toFixed(decimales).split(".");
  const miles = entera.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const signo = n < 0 && Number(Math.abs(n).toFixed(decimales)) !== 0 ? "-" : "";
  return signo + miles + (fraccion ? "," + fraccion : "");
}

export function formatearPesos(valor, decimales = 2) {
  const texto = formatearNumero(valor, decimales);
  return texto === SIN_DATO ? texto : `$ ${texto}`;
}

// 0.8 -> "80,0 %" (porcentajes con 1 decimal).
export function formatearProporcion(valor, decimales = 1) {
  const texto = formatearNumero(Number(valor) * 100, decimales);
  return texto === SIN_DATO ? texto : `${texto} %`;
}

const SOLO_FECHA = /^(\d{4})-(\d{2})-(\d{2})$/;

// "2026-12-20" -> "20/12/2026". Una fecha sin hora no se mueve de zona.
export function formatearFecha(iso) {
  if (iso == null || iso === "") return SIN_DATO;
  const m = SOLO_FECHA.exec(String(iso));
  if (m) return `${m[3]}/${m[2]}/${m[1]}`;
  return formatearFechaHora(iso, false);
}

const dos = (n) => String(n).padStart(2, "0");

// "2026-12-12T12:00:00+00:00" -> "12/12/2026 07:00" (24 horas, hora de Bogotá).
export function formatearFechaHora(iso, conHora = true) {
  if (iso == null || iso === "") return SIN_DATO;
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return SIN_DATO;
  const f = new Date(t + ZONA_BOGOTA_MS);
  const dia = `${dos(f.getUTCDate())}/${dos(f.getUTCMonth() + 1)}/${f.getUTCFullYear()}`;
  return conHora ? `${dia} ${dos(f.getUTCHours())}:${dos(f.getUTCMinutes())}` : dia;
}

// Los uuid se leen mal en una celda: los primeros 8 caracteres, el completo en el detalle.
export function abreviarCodigo(valor) {
  if (valor == null || valor === "") return SIN_DATO;
  const t = String(valor);
  return t.length > 12 ? `${t.slice(0, 8)}…` : t;
}

// Títulos con tilde de los campos que ya salen por la API, para el detalle. Un campo que
// no esté aquí se titula a partir de su nombre ("monto_cop" -> "Monto cop"); una columna de
// la tabla con su propio `titulo` manda sobre esto.
const ETIQUETAS = {
  id: "Código",
  organizacion_id: "Organización",
  usuario_id: "Usuario",
  beneficiario_id: "Beneficiario",
  negocio_id: "Negocio",
  jornada_id: "Jornada",
  programa_id: "Programa",
  entregador_id: "Entregador",
  zona_codigo: "Zona",
  direccion: "Dirección",
  descripcion: "Descripción",
  ubicacion: "Ubicación",
  creado_en: "Creado el",
  anulado_en: "Anulado el",
  anulado_por: "Anulado por",
  anulado_motivo: "Motivo de la anulación",
};

export function titularClave(clave) {
  if (ETIQUETAS[clave]) return ETIQUETAS[clave];
  const t = String(clave).replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}

// Texto de una celda según el tipo de su columna. Un valor vacío es "sin dato", nunca una celda en blanco.
export function formatearValor(valor, columna = {}) {
  if (valor === null || valor === undefined || valor === "") return SIN_DATO;
  switch (columna.tipo) {
    case "fecha": return formatearFecha(valor);
    case "fechahora": return formatearFechaHora(valor);
    case "entero": return formatearNumero(valor, 0);
    case "decimal": return formatearNumero(valor, columna.decimales ?? 2);
    case "pesos": return formatearPesos(valor, columna.decimales ?? 2);
    case "proporcion": return formatearProporcion(valor, columna.decimales ?? 1);
    case "codigo": return abreviarCodigo(valor);
    default:
      if (typeof valor === "boolean") return valor ? "sí" : "no";
      if (typeof valor === "object") return JSON.stringify(valor);
      return String(valor);
  }
}

export const ES_NUMERICO = new Set(["entero", "decimal", "pesos", "proporcion"]);
