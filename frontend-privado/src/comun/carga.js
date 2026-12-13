// Mensaje de carga con elemento en movimiento (REGLAS-DISENO-ZENDA §7 y §11.5).
// Aparece si la espera pasa de 300 ms. A los 8 s el mensaje dice que sigue cargando.
// Con prefers-reduced-motion la barra no se mueve y el mensaje cuenta los segundos.
import { el } from "./dom.js";

const ESPERA_VISIBLE_MS = 300;
const ESPERA_LARGA_S = 8;

const sinMovimiento = () =>
  typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// Devuelve la función que quita el indicador. `mensaje` nombra lo que carga:
// "Cargando mis entregas…".
export function mostrarCarga(contenedor, mensaje, { esqueleto = false } = {}) {
  const texto = el("span");
  const contador = el("span", { "aria-hidden": "true" });
  const caja = el(
    "div",
    { class: "carga", role: "status", hidden: true },
    el("div", { class: "carga-barra", "aria-hidden": "true" }, el("span")),
    el("p", { class: "carga-mensaje" }, texto, contador),
    esqueleto && el("div", { class: "esqueleto", "aria-hidden": "true" }, el("span"), el("span"), el("span")),
  );
  contenedor.append(caja);

  let segundos = 0;
  const pintar = () => {
    texto.textContent = segundos >= ESPERA_LARGA_S ? `${mensaje} Sigue cargando: la consulta es grande o la conexión es lenta.` : mensaje;
    contador.textContent = sinMovimiento() ? ` (${segundos} s)` : "";
  };
  pintar();

  const aparecer = setTimeout(() => {
    caja.hidden = false;
  }, ESPERA_VISIBLE_MS);
  const reloj = setInterval(() => {
    segundos += 1;
    pintar();
  }, 1000);

  return () => {
    clearTimeout(aparecer);
    clearInterval(reloj);
    caja.remove();
  };
}
