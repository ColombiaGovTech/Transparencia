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
// La página vuelve a pedir el corte cuando vence su intervalo (ADR 0010 §2): el mismo de
// INTERVALO_SEGUNDOS en observatorio/rutas.py, que es también el max-age de la respuesta.
export const INTERVALO_CORTE_MS = 60_000;
export const GEOMETRIA_DISTINTA = "La geometría de este corte no coincide con la del sitio. Las cifras siguen en la tabla.";
export const GEOMETRIA_SIN_VERSION = "El corte no dice con qué geometría se calculó, así que no se dibuja el mapa. Las cifras siguen en la tabla.";

// Clases de cielo con cortes escritos (desviación del 2026-12-13) (lineamientos, "Mapas y gráficos"). Ninguna cifra publicada
// está entre 1 y 4, así que la primera clase con datos empieza en 5.
export const CLASES = [
  { desde: 0, hasta: 0, etiqueta: "0", relleno: "#f2f2f2" },
  { desde: 5, hasta: 9, etiqueta: "5 a 9", relleno: "#d4ecfa" },
  { desde: 10, hasta: 19, etiqueta: "10 a 19", relleno: "#8fcdef" },
  { desde: 20, hasta: Infinity, etiqueta: "20 o más", relleno: "#3d9bd1" },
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

// CL-7: las cifras solo se unen con las zonas si el corte declara la misma versión de geometría
// que la del sitio. Si el corte no la declara, tampoco se dibuja (falla cerrado). Devuelve el
// motivo para no dibujar, o null si se puede.
export function motivoSinMapa(versionDelCorte, versionDelSitio) {
  if (!versionDelCorte) return GEOMETRIA_SIN_VERSION;
  if (versionDelCorte !== versionDelSitio) return GEOMETRIA_DISTINTA;
  return null;
}

// Gráfica de entregas (CA-5, CA-17): una cifra protegida no se dibuja como barra ni como cero;
// su rótulo dice por qué falta. Si ninguna es un número, no hay gráfica que dibujar.
export function serieDeEntregas(total, cortos) {
  const metricas = METRICAS_DE_ENTREGA.map((m) => ({ clave: m.clave, valor: total?.[m.clave] }));
  return {
    etiquetas: metricas.map((m) => (esNumero(m.valor) ? cortos[m.clave] : `${cortos[m.clave]} (${textoDeCifra(m.valor).toLowerCase()})`)),
    valores: metricas.map((m) => (esNumero(m.valor) ? m.valor : null)),
    hayNumeros: metricas.some((m) => esNumero(m.valor)),
  };
}

// ¿Hay alguna cifra protegida o sin dato en lo que se muestra? Entonces se explica en texto visible.
export function hayCifrasOcultas(filas) {
  return filas.some((f) => METRICAS.some((m) => ["protegido", "menos"].includes(tipoDeCifra(f?.[m.clave]))));
}

// Embudo por ciudad (pasos I4 y C2). Cada paso cuenta personas distintas y es parte del anterior.
// "Verificados" no existe como dato: el registro no guarda una verificación del negocio, así que
// se muestra "sin dato" y no se calcula. Las cifras llegan ya suprimidas desde la API.
export const PASOS_DEL_EMBUDO = [
  { clave: "personas_registradas", titulo: "Registrados", detalle: "Personas con un negocio registrado" },
  { clave: null, titulo: "Verificados", detalle: "Sin dato: el registro todavía no guarda la verificación del negocio" },
  { clave: "personas_con_apoyo", titulo: "Con apoyo", detalle: "Con al menos una entrega programada, reportada o confirmada" },
  { clave: "personas_con_entrega", titulo: "Entregados", detalle: "La entidad reportó la entrega o quien recibe la confirmó" },
  { clave: "personas_atendidas", titulo: "Confirmados por quien recibe", detalle: "Confirmaron con su QR que la recibieron" },
];

// Pasos con su valor y el ancho de su barra en porcentaje del primer paso. Solo hay barra cuando
// el paso y "registrados" son números; una cifra protegida nunca se dibuja como barra ni como cero.
export function pasosDe(total) {
  const base = total?.personas_registradas;
  return PASOS_DEL_EMBUDO.map((p) => {
    const valor = p.clave ? total?.[p.clave] : undefined;
    const ancho = esNumero(valor) && esNumero(base) && base > 0 ? Math.round((valor / base) * 100) : null;
    return { ...p, valor, ancho };
  });
}

// Comparación entre ciudades: confirmados sobre registrados, solo si las dos cifras se publicaron.
export function proporciones(ciudades) {
  return (ciudades ?? []).map((c) => {
    const reg = c.personas_registradas;
    const conf = c.personas_atendidas;
    const ok = esNumero(reg) && esNumero(conf) && reg > 0;
    return { ciudad: c.ciudad, reg, conf, porcentaje: ok ? Math.round((conf / reg) * 100) : null };
  });
}

// Las cinco preguntas por ciudad (portada I1 y paso C2): qué, quién entrega y cuándo llegan de la API
// como desgloses de las entregas hechas (reportadas o confirmadas), ya suprimidos.
export const DIMENSIONES = [
  { clave: "que", pregunta: "Qué se entrega", detalle: "Entregas hechas por tipo de apoyo" },
  { clave: "quien_entrega", pregunta: "Quién entrega", detalle: "Entregas hechas por tipo de entidad" },
  { clave: "cuando", pregunta: "Cuándo", detalle: "Entregas hechas por semana de la jornada" },
];

export function rotuloDeCategoria(dimension, categoria) {
  const semana = /^Semana del (\d{4})-(\d{2})-(\d{2})$/.exec(categoria);
  if (dimension === "cuando" && semana) return `Semana del ${semana[3]}/${semana[2]}/${semana[1]}`;
  return categoria.charAt(0).toUpperCase() + categoria.slice(1);
}

// Filas con su ancho en porcentaje de la mayor cifra publicada de la misma dimensión.
export function barrasDe(total, dimension) {
  const filas = total?.desgloses?.[dimension] ?? [];
  const maximo = Math.max(0, ...filas.map((f) => (esNumero(f.valor) ? f.valor : 0)));
  return filas.map((f) => ({
    ...f,
    rotulo: rotuloDeCategoria(dimension, f.categoria),
    ancho: esNumero(f.valor) && maximo > 0 ? Math.round((f.valor / maximo) * 100) : null,
  }));
}
