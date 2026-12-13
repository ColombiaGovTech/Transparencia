// Nombres de los estados de una entrega, iguales en todas las pantallas (lineamientos,
// "Etiqueta de estado"; docs/flujos/estados-de-la-entrega.md). Cancelada se muestra como
// estado, aunque en la base es una entrega anulada con motivo, que sigue visible.
export const ESTADOS_DE_ENTREGA = {
  programada: "Programada",
  asignada: "Asignada",
  en_camino: "En camino",
  reportada: "Reportada como entregada",
  confirmada: "Confirmada por beneficiario",
  observada: "Observada",
};

// Observada y Cancelada piden revisión humana: van en alarma. Las demás son neutras.
export const ESTADOS_EN_ALARMA = new Set(["observada", "cancelada"]);

export function claveDeEstado(entrega) {
  return entrega?.anulado_en ? "cancelada" : entrega?.estado;
}

export function nombreDeEstado(clave) {
  if (clave === "cancelada") return "Cancelada";
  return ESTADOS_DE_ENTREGA[clave] ?? clave ?? "sin dato";
}
