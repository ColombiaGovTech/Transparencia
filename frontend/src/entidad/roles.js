// Roles de la entidad y textos fijados del issue #14. Carril 4.
// Decisión del 2026-12-12 (#47, CA-27): `admin` crea cuentas y concesiones, `entidad` opera
// (importa, resuelve coincidencias, crea jornadas) y `consulta` solo lee lo de su organización
// (el veedor entra con este rol).
export const ROLES_DE_ENTIDAD = ["entidad", "admin", "consulta"];
export const QUE_OPERAN = ["entidad", "admin"];

export const TEXTOS = {
  vacio: "Todavía no hay registros en esta área.", // CL-4
};
