// Arranque. Cada carpeta src/AREA/ con un area.js se registra sola: agregar un área no exige
// tocar este archivo (ver README). area.js solo describe el área; sus páginas se cargan aparte.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./comun/estilos.css";
import { Aplicacion } from "./comun/aplicacion.jsx";

const areas = Object.values(import.meta.glob("./*/area.js", { eager: true })).map((m) => m.default);

createRoot(document.getElementById("app")).render(
  <StrictMode>
    <Aplicacion areas={areas} />
  </StrictMode>,
);
