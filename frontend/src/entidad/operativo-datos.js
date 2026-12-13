// Lógica del mapa operativo sin React ni navegador, para probarla en Node (issue #21).
// Une las entregas de la organización con el negocio de cada beneficiario en la zona de la
// jornada. "Fallidas" es una vista: reúne observadas y canceladas (anuladas con motivo); no es
// un estado de la entrega (CA-3).

import { ESTADOS_DE_ENTREGA } from "../comun/estados-entrega.js";
import { ciudadDeZona } from "../zonas/capas-dane.js";

export const ETIQUETAS_DE_ESTADO = ESTADOS_DE_ENTREGA;

export const GRUPOS = [
  { clave: "pendientes", titulo: "Pendientes" },
  { clave: "reportadas", titulo: "Reportadas" },
  { clave: "confirmadas", titulo: "Confirmadas" },
  { clave: "fallidas", titulo: "Fallidas" },
];

export const SIN_ENTREGAS = "No hay entregas en curso."; // #21 CL-4
export const SIN_UBICACION = "Sin ubicación"; // #21 CL-5
export const INTERVALO_SONDEO_MS = 15000; // #21 CA-7, ADR 0010

export function grupoDe(entrega) {
  if (entrega.anulado_en) return "fallidas"; // cancelada: anulada con motivo
  switch (entrega.estado) {
    case "programada":
    case "asignada":
    case "en_camino":
      return "pendientes";
    case "reportada":
      return "reportadas";
    case "confirmada":
      return "confirmadas";
    case "observada":
      return "fallidas";
    default:
      return null;
  }
}

export function etiquetaDe(entrega) {
  return entrega.anulado_en ? "Cancelada" : (ETIQUETAS_DE_ESTADO[entrega.estado] ?? entrega.estado);
}

// Punto del negocio del beneficiario en la zona de la jornada; si tiene varios, el de esa zona.
function negocioDe(negociosPorBeneficiario, beneficiarioId, zona) {
  const lista = negociosPorBeneficiario.get(beneficiarioId) ?? [];
  return lista.find((n) => n.zona_codigo === zona) ?? lista[0] ?? null;
}

export function unir({ entregas = [], negocios = [], jornadas = [] }) {
  const porBeneficiario = new Map();
  for (const n of negocios) {
    if (n.anulado_en) continue;
    if (!porBeneficiario.has(n.beneficiario_id)) porBeneficiario.set(n.beneficiario_id, []);
    porBeneficiario.get(n.beneficiario_id).push(n);
  }
  const jornadaPorId = new Map(jornadas.map((j) => [j.id, j]));
  return entregas
    .map((e) => {
      const jornada = jornadaPorId.get(e.jornada_id) ?? null;
      const negocio = negocioDe(porBeneficiario, e.beneficiario_id, jornada?.zona_codigo);
      const coords = negocio?.ubicacion?.type === "Point" ? negocio.ubicacion.coordinates : null;
      return {
        id: e.id,
        estado: e.estado,
        etiqueta: etiquetaDe(e),
        grupo: grupoDe(e),
        jornadaId: e.jornada_id,
        jornada: jornada?.nombre ?? "Jornada sin nombre",
        zona: jornada?.zona_codigo ?? null,
        negocio: negocio?.nombre ?? null,
        punto: coords ? { lat: coords[1], lon: coords[0] } : null,
      };
    })
    .filter((x) => x.grupo !== null);
}

export function resumenPorJornada(items) {
  const filas = new Map();
  for (const x of items) {
    if (!filas.has(x.jornadaId)) filas.set(x.jornadaId, { jornadaId: x.jornadaId, jornada: x.jornada, zona: x.zona, pendientes: 0, reportadas: 0, confirmadas: 0, fallidas: 0 });
    filas.get(x.jornadaId)[x.grupo] += 1;
  }
  return [...filas.values()].sort((a, b) => a.jornada.localeCompare(b.jornada, "es"));
}

export function filtrar(items, { jornadaId = "", grupo = "" } = {}) {
  return items.filter((x) => (!jornadaId || x.jornadaId === jornadaId) && (!grupo || x.grupo === grupo));
}

// Ciudad de las capas de zona por defecto: la de las zonas de las entregas (el código de zona
// empieza con el nombre de la ciudad, CALI-001). Si hay varias, la que más entregas tiene; sin
// ninguna reconocible, null.
export function ciudadDeLasEntregas(items) {
  const cuenta = new Map();
  for (const x of items) {
    const c = ciudadDeZona(x.zona);
    if (c) cuenta.set(c, (cuenta.get(c) ?? 0) + 1);
  }
  return [...cuenta].sort((a, b) => b[1] - a[1])[0]?.[0] ?? null;
}
