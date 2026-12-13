// Decide qué pantalla corresponde a una dirección, sin React ni navegador, para poder probarlo
// en Node (scripts/probar-base.mjs). Direcciones por hash: #/AREA/PAGINA, que funcionan en
// Cloudflare Pages sin reglas de redirección.
//
// Un área es { id, titulo, roles, publica?, paginas } y una página { ruta, titulo, endpoint,
// roles?, cargar }. `roles` en una página la restringe dentro de su área: el menú no la ofrece
// a otro rol y la dirección directa responde "denegada". Es una comodidad de la interfaz, no
// una barrera: lo que protege el dato es la API con las políticas de la base.

export function partesDelHash(hash) {
  return String(hash ?? "").replace(/^#\/?/, "").split("/").filter(Boolean);
}

const veArea = (area, sesion) => area.publica || (sesion != null && area.roles.includes(sesion.rol));
const vePagina = (pagina, sesion) => !pagina.roles || (sesion != null && pagina.roles.includes(sesion.rol));

// Áreas que la persona puede ver, cada una solo con las páginas de su rol (para el menú).
export function areasVisibles(areas, sesion) {
  return areas
    .filter((a) => veArea(a, sesion))
    .map((a) => ({ ...a, paginas: a.paginas.filter((p) => vePagina(p, sesion)) }))
    .filter((a) => a.paginas.length > 0);
}

// Devuelve { tipo, area?, pagina?, redirigir? }.
//   tipo: "entrada" | "pagina" | "denegada" | "inexistente" | "sin-rol"
//   redirigir: hash al que conviene llevar la barra (sin agregar al historial), si cambia.
export function resolver({ hash, sesion, areas }) {
  let [areaId, paginaId] = partesDelHash(hash);
  const visibles = areasVisibles(areas, sesion);
  const ir = (area) => ({ tipo: "pagina", area, pagina: area.paginas[0], redirigir: `#/${area.id}/${area.paginas[0].ruta}` });

  if (!sesion) {
    if (areaId === "entrada") return { tipo: "entrada" };
    const publica = areas.find((a) => a.id === areaId && a.publica);
    if (!publica) {
      const portada = visibles[0];
      return portada ? ir(portada) : { tipo: "entrada", redirigir: "#/entrada" };
    }
  } else if (!areaId || areaId === "entrada") {
    const inicio = visibles.find((a) => !a.publica);
    if (inicio) return ir(inicio);
    if (!sesion.rol) return { tipo: "sin-rol" };
    return visibles[0] ? ir(visibles[0]) : { tipo: "sin-rol" };
  }

  const area = areas.find((a) => a.id === areaId);
  if (!area) return { tipo: "inexistente" };
  const pagina = paginaId ? area.paginas.find((p) => p.ruta === paginaId) : area.paginas.find((p) => vePagina(p, sesion));
  if (!pagina) return { tipo: "inexistente", area };
  if (!veArea(area, sesion) || !vePagina(pagina, sesion)) return { tipo: "denegada", area, pagina };
  return { tipo: "pagina", area, pagina, redirigir: paginaId ? undefined : `#/${area.id}/${pagina.ruta}` };
}
