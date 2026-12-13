// Área del comerciante (carril 3). Este archivo solo describe el área: lo lee también
// `npm run probar` en Node. Cada página es { ruta, titulo, endpoint, roles?, cargar }, donde
// `cargar` importa el componente aparte, para que no viaje en la primera carga.
export default {
  id: "comerciante",
  titulo: "Comerciante",
  roles: ["comerciante"],
  paginas: [
    { ruta: "mi-registro", titulo: "Mi registro", endpoint: "/api/identidad/beneficiarios", cargar: () => import("./mi-registro.jsx") },
  ],
};
