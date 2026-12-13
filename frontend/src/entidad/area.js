// Área de la entidad: alcaldía, gobernación, ministerio, fundación, empresa o veedor (carril 4).
// Portal del issue #14: inicio con la organización y los accesos que permite el rol, y el marco
// de cada área con su estado vacío. Cada área la completa el issue de su función.
//
// Este archivo solo describe el área (lo lee también `npm run probar` en Node). `roles` en una
// página la deja solo para esos roles: el menú no la ofrece a los demás y la dirección directa
// responde "Acceso denegado" (CA-4). Decisión del 2026-12-12 (#47): `entidad` opera, `admin`
// además crea cuentas y `consulta` solo lee lo de su organización. Las pantallas del portal son
// de lectura, así que los tres roles las ven, igual que la API; lo que el rol consulta no tendrá
// son las acciones (importar, resolver, crear jornadas) que agregan los issues de cada función.
// Quien protege el dato es la API.
import { ROLES_DE_ENTIDAD } from "./roles.js";

export default {
  id: "entidad",
  titulo: "Entidad",
  roles: ROLES_DE_ENTIDAD,
  paginas: [
    {
      ruta: "inicio",
      titulo: "Inicio",
      endpoint: "/api/identidad/organizaciones",
      descripcion: "Organización de la sesión y accesos del rol.",
      cargar: () => import("./inicio.jsx"),
    },
    {
      ruta: "importaciones",
      titulo: "Importaciones",
      endpoint: "/api/ingesta/registros-ayuda?incluir_anuladas=true",
      descripcion: "Archivos CSV o XLSX que la organización importó, con sus registros.",
      cargar: () => import("./importaciones.jsx"),
    },
    {
      ruta: "registros-ayuda",
      titulo: "Registros de ayuda",
      endpoint: "/api/ingesta/registros-ayuda",
      descripcion: "Ayudas que la organización ya entregó, según sus archivos importados.",
      cargar: () => import("./registros-ayuda.jsx"),
    },
    {
      ruta: "coincidencias",
      titulo: "Coincidencias",
      endpoint: "/api/conciliacion/senales-registro-ciudadano",
      descripcion: "Posibles duplicados y complementos por revisar. Una persona decide cada vínculo.",
      cargar: () => import("./coincidencias.jsx"),
    },
    {
      ruta: "puntaje",
      titulo: "Puntaje de recepción previa",
      endpoint: "/api/entregas/jornadas",
      descripcion: "Candidatos de cada jornada, de menor a mayor probabilidad de haber recibido. Ordena, no excluye.",
      cargar: () => import("./puntaje.jsx"),
    },
    {
      ruta: "jornadas",
      titulo: "Jornadas",
      endpoint: "/api/entregas/jornadas",
      descripcion: "Jornadas de entrega por zona, con su fecha y su programa.",
      cargar: () => import("./jornadas.jsx"),
    },
    {
      ruta: "entregas",
      titulo: "Entregas",
      endpoint: "/api/entregas/entregas",
      descripcion: "Cada entrega con su estado escrito, de programada a confirmada u observada.",
      cargar: () => import("./entregas.jsx"),
    },
    {
      ruta: "oferta",
      titulo: "Oferta de la entidad",
      endpoint: "/api/oferta/propias",
      descripcion: "Oferta de apoyo que publica la organización, con contacto institucional y enlace oficial (ADR 0023).",
      cargar: () => import("./oferta.jsx"),
    },
    {
      ruta: "mapa-operativo",
      titulo: "Mapa operativo",
      endpoint: "/api/entregas/jornadas",
      descripcion: "Estado de las entregas de las jornadas activas, por zona.",
      cargar: () => import("./mapa-operativo.jsx"),
    },
  ],
};
