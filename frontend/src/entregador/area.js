// Área del entregador (carril 3), pensada para celular. Solo describe el área (ver comerciante/area.js).
export default {
  id: "entregador",
  titulo: "Entregador",
  roles: ["entregador"],
  paginas: [
    { ruta: "mis-entregas", titulo: "Mis entregas", endpoint: "/api/entregas/entregas", cargar: () => import("./mis-entregas.jsx") },
  ],
};
