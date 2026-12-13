// Capas DANE de los mapas de zonas, sin React ni Leaflet, para probarlas en Node. Las usan el
// observatorio público y el mapa operativo de la entidad: las dos superficies muestran las mismas
// capas, cada una con su fuente y su corte. Todas son cifras públicas por zona (hexágono de 400 m,
// método hex400-v1): ninguna lleva puntos de negocios ni de personas, y la suma de negocios de las
// zonas no se publica como total de la ciudad.
import { formatearFecha, formatearNumero } from "../comun/formato.js";
import { PRIORIDADES, textoDeZona } from "../observatorio/prioridad-datos.js";

// Línea fija bajo el selector de capas: no cambia con la capa ni con la ciudad.
export const LINEA_FIJA =
  "Estas capas son las que usamos para priorizar los polígonos (método hex400-v1: negocios 40 %, pobreza multidimensional 30 %, daño del sismo 30 %).";
export const NOTA_COMPARACION = "Los puntajes se comparan dentro de cada ciudad, no entre ciudades.";
export const NOTA_FACTORES = "El DANE ajustó los factores de expansión de agosto de 2026 por el sismo.";
export const NOTA_ESCALAS =
  "La GEIH describe el área metropolitana y el IPM, el municipio: no se suman ni se comparan entre sí.";
export const CIUDADES_DANE = ["Cali", "Pereira", "Manizales"];

// Colores: solo los tokens de docs/diseno/tokens.css (cielo, marca y neutros). El rojo de alarma queda para lo anormal.
const CIELO = ["#eaf6fd", "#8fcdef", "#3d9bd1", "#0b6a9a", "#064263"]; // cielo-fondo, cielo, cielo-medio, cielo-tinta, marca-activa
const NEUTROS = ["#d2d4d4", "#747878", "#555959", "#171919"]; // regla, control, secundario, tinta
const BORDE_CIELO = "#0b6a9a";
const BORDE_NEUTRO = "#747878";

const SIN_DATO = { etiqueta: "Sin dato", relleno: "#ffffff", opacidad: 0.35, discontinuo: true };

const FUENTES_DE_DANO = {
  Cali: "Microsoft AI for Good, ICube-SERTIT y evaluación satelital de construcciones de Cali (datos.gov.co, 5vy8-gpw8)",
  Pereira: "Microsoft AI for Good, ICube-SERTIT y habitabilidad de la Alcaldía de Pereira (corte del 24 de noviembre, sin direcciones)",
  Manizales: "UNOSAT, ICube-SERTIT y encuesta de la Cámara de Comercio de Manizales por Caldas (corte del 2 de septiembre, solo conteos por manzana)",
};

const desdeAntes = (antes, etiquetas, rellenos, opacidades) =>
  antes.map((a, i) => ({ antes: a, etiqueta: etiquetas[i], relleno: rellenos[i], opacidad: opacidades[i] }));

export const CAPAS = [
  {
    clave: "prioridad",
    titulo: "Prioridad de la zona",
    unidad: "prioridad 1, 2 o 3",
    borde: BORDE_CIELO,
    sinDato: SIN_DATO,
    aviso: NOTA_COMPARACION,
  },
  {
    clave: "negocios",
    titulo: "Negocios por zona",
    unidad: "unidades económicas",
    borde: BORDE_CIELO,
    clases: desdeAntes([20, 100, 500, 2000, Infinity], ["5 a 19", "20 a 99", "100 a 499", "500 a 1.999", "2.000 o más"], CIELO, [0.7, 0.7, 0.7, 0.7, 0.75]),
    sinDato: { ...SIN_DATO, etiqueta: "Menos de 5 o sin dato" },
    aviso: "Son unidades económicas de antes del sismo. Una zona ausente no tiene negocios en el conteo del DANE de 2021; no prueba que no haya tenido daño. La suma de las zonas no es el total de la ciudad.",
    fuente: "DANE, conteo de unidades económicas 2021 (visor del CNUE, geoportal), descargado el 12/12/2026, sumado por zona.",
  },
  {
    clave: "pobreza",
    titulo: "Pobreza multidimensional por zona",
    unidad: "% (IPM promedio de las manzanas de la zona)",
    borde: BORDE_NEUTRO,
    clases: desdeAntes([5, 10, 20, 30, Infinity], ["Menos de 5 %", "5 a 9,9 %", "10 a 19,9 %", "20 a 29,9 %", "30 % o más"], Array(5).fill(CIELO[3]), [0.15, 0.3, 0.5, 0.7, 0.9]),
    sinDato: { ...SIN_DATO, etiqueta: "Sin IPM en las manzanas de la zona" },
    aviso: "Promedio del IPM de las manzanas de la zona, ponderado por las personas del censo de 2018; las manzanas sin IPM no entran. El puntaje de prioridad usa la categoría de vulnerabilidad del DANE; esta capa muestra el promedio del IPM. No es la cifra municipal de la tarjeta de la ciudad, que sale del IPM del municipio.",
    fuente: "DANE, IPM por manzana, censo 2018 (geoportal), descargado el 12/12/2026.",
  },
  {
    clave: "dano",
    titulo: "Daño del sismo por zona",
    unidad: "componente de golpe, de 0 a 1",
    borde: BORDE_NEUTRO,
    clases: desdeAntes([0.25, 0.5, 0.75, Infinity], ["Menos de 0,25", "0,25 a 0,49", "0,50 a 0,74", "0,75 o más"], NEUTROS, [0.7, 0.7, 0.7, 0.8]),
    sinDato: SIN_DATO,
    aviso: "Componente de golpe: 70 % edificaciones con daño observado y 30 % intensidad del ShakeMap del USGS (evento us6000tjl2), en percentil dentro de la ciudad. Borde discontinuo: sin daño observado, porque la cobertura es parcial y cero no prueba ausencia de daño; solo cuenta la intensidad.",
    fuente: "Daño observado: {danio}. Intensidad: USGS, ShakeMap del evento us6000tjl2.",
  },
];

export const capaDe = (clave) => CAPAS.find((c) => c.clave === clave) ?? null;

export function fuenteDeCapa(clave, ciudad) {
  const capa = capaDe(clave);
  if (!capa?.fuente) return null;
  return capa.fuente.replace("{danio}", FUENTES_DE_DANO[ciudad] ?? "sin dato");
}

// Valor que la capa pinta en una zona (null si no hay). `propiedades` es la zona de la capa de
// prioridad; `extra` es la de capas-dane/CIUDAD.json (IPM y golpe), unida por identificador.
export function valorDeCapa(clave, propiedades, extra) {
  switch (clave) {
    case "prioridad": return propiedades?.prioridad ?? null;
    case "negocios": return propiedades?.negocios_estimados ?? null;
    case "pobreza": return extra?.ipm ?? null;
    case "dano": return extra?.golpe ?? null;
    default: return null;
  }
}

// Clase de color de un valor: la primera cuyo límite superior lo supera. null si no hay valor.
export function claseDeValor(clave, valor) {
  if (clave === "prioridad") return PRIORIDADES.find((p) => p.valor === valor) ?? null;
  const capa = capaDe(clave);
  if (valor == null || !Number.isFinite(valor)) return null;
  if (clave === "negocios" && valor < 5) return null; // menos de 5 no se publica
  return capa?.clases?.find((c) => valor < c.antes) ?? null;
}

// Estilo de Leaflet de una zona en una capa. Lo que no tiene valor va con trazo discontinuo y
// relleno claro, para que no dependa solo del color.
export function estiloDeZona(clave, propiedades, extra) {
  const capa = capaDe(clave);
  const clase = claseDeValor(clave, valorDeCapa(clave, propiedades, extra));
  const base = { color: capa?.borde ?? BORDE_CIELO, weight: 0.6, dashArray: null };
  if (!clase) return { ...base, dashArray: "3 3", fillColor: SIN_DATO.relleno, fillOpacity: SIN_DATO.opacidad };
  const discontinuo = clave === "dano" && propiedades?.afectacion === "sin dato";
  return { ...base, weight: discontinuo ? 1.2 : 0.6, dashArray: discontinuo ? "3 3" : null, fillColor: clase.relleno, fillOpacity: clase.opacidad };
}

export function textoDeZonaEnCapa(clave, propiedades, extra) {
  const comuna = propiedades?.comuna ?? "sin dato";
  switch (clave) {
    case "negocios": {
      const n = propiedades?.negocios_estimados;
      return `${comuna} · unidades económicas en el visor del CNUE 2021: ${n == null ? "menos de 5 o sin dato" : formatearNumero(n)}`;
    }
    case "pobreza": {
      const v = extra?.ipm;
      return `${comuna} · IPM promedio de las manzanas de la zona (censo 2018): ${v == null ? "sin dato" : `${formatearNumero(v, 1)} %`}`;
    }
    case "dano": {
      const v = extra?.golpe;
      const af = propiedades?.afectacion === "sin dato" ? "sin daño observado (cobertura parcial)" : `daño observado ${propiedades?.afectacion ?? "sin dato"}`;
      return `${comuna} · componente de golpe del sismo: ${v == null ? "sin dato" : formatearNumero(v, 2)} (de 0 a 1, dentro de la ciudad) · ${af}`;
    }
    default:
      return textoDeZona(propiedades);
  }
}

// Zonas por clase de la capa, para la leyenda y como lectura sin mapa. Cuenta zonas, no negocios.
export function resumenDeCapa(clave, geojson, datos) {
  const capa = capaDe(clave);
  const clases = clave === "prioridad" ? PRIORIDADES : (capa?.clases ?? []);
  const filas = clases.map((c) => ({ ...c, etiqueta: c.etiqueta ?? `${c.titulo}: ${c.detalle}`, total: 0 }));
  let sinDato = 0;
  for (const f of geojson?.features ?? []) {
    const extra = datos?.zonas?.[f.properties.zona];
    const clase = claseDeValor(clave, valorDeCapa(clave, f.properties, extra));
    const fila = clase && filas.find((x) => (clave === "prioridad" ? x.valor === clase.valor : x.antes === clase.antes));
    if (fila) fila.total += 1;
    else sinDato += 1;
  }
  return { clases: filas, sinDato, total: (geojson?.features ?? []).length };
}

// ---- Tarjetas de ciudad (GEIH y IPM por separado; no son una capa) ----

const ROTULOS = {
  "Proporción de ocupados informales": "DANE, GEIH ago-oct 2026, área metropolitana, solo cabecera",
  "Tasa de desocupación": "DANE, GEIH ago-oct 2026, área metropolitana",
  "Índice de pobreza multidimensional (IPM)": "DANE, censo 2018, municipio",
};

const TITULOS = {
  "Proporción de ocupados informales": "Ocupados informales",
  "Tasa de desocupación": "Desocupación",
  "Índice de pobreza multidimensional (IPM)": "Pobreza multidimensional",
};

function fechaCorta(valor) {
  const mes = /^(\d{4})-(\d{2})$/.exec(String(valor ?? ""));
  return mes ? `${mes[2]}/${mes[1]}` : formatearFecha(valor);
}

// Tres tarjetas por ciudad, con el valor exacto del CSV (44.9 -> "44,9 %") y su rótulo obligatorio.
// "grupo" separa la GEIH (área metropolitana) del IPM (municipio): no se muestran como una sola cifra.
export function tarjetasDeCiudad(filas, ciudad) {
  const orden = Object.keys(ROTULOS);
  return (filas ?? [])
    .filter((f) => f.ciudad === ciudad && ROTULOS[f.indicador])
    .sort((a, b) => orden.indexOf(a.indicador) - orden.indexOf(b.indicador))
    .map((f) => ({
      clave: f.indicador,
      titulo: TITULOS[f.indicador],
      grupo: f.indicador.startsWith("Índice") ? "ipm" : "geih",
      valor: f.valor_pct,
      texto: `${formatearNumero(f.valor_pct, 1)} %`,
      rotulo: ROTULOS[f.indicador],
      territorio: f.territorio_fuente,
      periodo: f.periodo,
      publicado: fechaCorta(f.publicado),
      consultado: fechaCorta(f.consultado),
      url: f.url_fuente,
    }));
}

// Ciudad de una zona de jornada: el código de zona empieza con el nombre de la ciudad (CALI-001).
export function ciudadDeZona(codigo) {
  const inicio = String(codigo ?? "").split("-")[0].toLowerCase();
  return CIUDADES_DANE.find((c) => c.toLowerCase() === inicio) ?? null;
}
