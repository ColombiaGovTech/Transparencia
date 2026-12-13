// Nombre visible de cada rol de la sesión. "consulta" es el rol de solo lectura del #47.
const ROLES = {
  comerciante: "Comerciante",
  entregador: "Entregador",
  entidad: "Entidad",
  admin: "Administración de la entidad",
  consulta: "Consulta (solo lectura)",
};
export const nombreDeRol = (rol) => ROLES[rol] ?? "Sin rol asignado";
