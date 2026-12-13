// Prioridad territorial con datos públicos (versión hex400-v1, corte 2026-12-12), sin React, para
// probarla en Node. Cada zona es un hexágono de 400 m de radio; cada manzana del DANE entra al
// hexágono que contiene su centro y solo quedan las zonas con negocios en el conteo DANE 2021.
// Son cifras públicas por manzana: no tocan personas ni registros de TRAZA.
import { formatearNumero } from "../comun/formato.js";

export const AFECTACIONES = [
  { clave: "alta", titulo: "Daño alto", relleno: "#171919" },
  { clave: "media", titulo: "Daño medio", relleno: "#747878" },
  { clave: "baja", titulo: "Sin daño observado, cobertura casi total", relleno: "#c9cccc" },
  { clave: "sin dato", titulo: "Sin dato de daño", relleno: "#ffffff" },
];

export const PRIORIDADES = [
  { valor: 1, titulo: "Prioridad 1", detalle: "20 % de zonas con mayor puntaje en la ciudad", relleno: "#285653", opacidad: 0.75 },
  { valor: 2, titulo: "Prioridad 2", detalle: "siguiente 30 %", relleno: "#5f8a87", opacidad: 0.55 },
  { valor: 3, titulo: "Prioridad 3", detalle: "el resto", relleno: "#b9cfcd", opacidad: 0.45 },
];

// Cuántas zonas hay por prioridad y, dentro de cada una, por afectación.
export function resumenDePrioridad(geojson) {
  const filas = PRIORIDADES.map((p) => ({ ...p, total: 0, porAfectacion: Object.fromEntries(AFECTACIONES.map((a) => [a.clave, 0])) }));
  for (const f of geojson?.features ?? []) {
    const fila = filas.find((x) => x.valor === f.properties.prioridad);
    if (!fila) continue;
    fila.total += 1;
    if (f.properties.afectacion in fila.porAfectacion) fila.porAfectacion[f.properties.afectacion] += 1;
  }
  return filas;
}

// Titular que concluye, contado sobre la capa pública de la ciudad.
export function titularDePrioridad(geojson, ciudad) {
  const p1 = resumenDePrioridad(geojson)[0];
  if (!p1 || p1.total === 0) return `Prioridad territorial en ${ciudad}`;
  const altas = p1.porAfectacion.alta;
  return `${formatearNumero(altas)} de las ${formatearNumero(p1.total)} zonas de prioridad 1 en ${ciudad} tienen daño alto observado`;
}

export function textoDeZona(p) {
  const negocios = p.negocios_estimados == null ? "menos de 5 o sin dato" : formatearNumero(p.negocios_estimados);
  return `${p.comuna} · prioridad ${p.prioridad} · puntaje ${formatearNumero(p.puntaje, 2)} · unidades económicas en el visor del CNUE 2021: ${negocios} · afectación: ${p.afectacion}`;
}
