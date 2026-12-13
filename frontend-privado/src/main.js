// Arranque. Cada carpeta src/AREA/ con un area.js se registra sola: agregar un área
// no exige tocar este archivo (ver README).
import "./comun/estilos.css";
import { iniciar } from "./comun/ruteador.js";

const areas = Object.values(import.meta.glob("./*/area.js", { eager: true })).map((m) => m.default);

iniciar(document.getElementById("app"), areas);
