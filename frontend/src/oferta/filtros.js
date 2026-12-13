// Filtros del catálogo de oferta (pasos I7 y C5). Sin React, para probarlos en Node
// (scripts/probar-oferta.mjs). Cada filtro se aplica al elegirlo; no hay botón de aplicar.
export const VACIO = { foco: "", ciudad: "", nivel: "", entidad: "", texto: "" };

// La búsqueda por texto espera a que la persona deje de escribir para no consultar en cada letra.
export const ESPERA_TEXTO_MS = 300;

export function rutaDeOfertas(filtros) {
  const q = new URLSearchParams(Object.entries(filtros ?? {}).filter(([, v]) => v));
  const texto = q.toString();
  return `/api/oferta/ofertas${texto ? `?${texto}` : ""}`;
}

export const hayFiltros = (filtros) => Object.values(filtros ?? {}).some(Boolean);
