// Agrupa los registros de ayuda por archivo de origen, para la pantalla de importaciones.
// Sin React, para probarlo en Node (scripts/probar-entidad.mjs).
export function agruparPorArchivo(filas) {
  const grupos = new Map();
  for (const f of filas ?? []) {
    const clave = f.archivo_origen || "Sin archivo de origen";
    const g = grupos.get(clave) ?? { archivo: clave, registros: 0, anulados: 0, ultimo: null };
    g.registros += 1;
    if (f.anulado_en) g.anulados += 1;
    if (f.creado_en && (!g.ultimo || f.creado_en > g.ultimo)) g.ultimo = f.creado_en;
    grupos.set(clave, g);
  }
  return [...grupos.values()].sort((a, b) => String(b.ultimo ?? "").localeCompare(String(a.ultimo ?? "")));
}
