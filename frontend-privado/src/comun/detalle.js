// Panel de detalle de un registro (REGLAS-DISENO-ZENDA §11.3): muestra TODOS los
// campos del registro, un campo vacío como "sin dato", y es el mismo desde cualquier
// tabla. No bloquea la pantalla: se cierra con Esc, con su botón o con un clic fuera.
// En celular sube desde abajo como una hoja.
import { el } from "./dom.js";
import { formatearValor, SIN_DATO, titularClave } from "./formato.js";

let abierto = null; // { panel, alCerrar, origen }

// devolverFoco: con teclado o con el botón, el foco vuelve a "Ver →"; con un clic fuera, no.
export function cerrarDetalle({ devolverFoco = false } = {}) {
  if (!abierto) return;
  const { panel, alCerrar, origen, quitarEscucha } = abierto;
  abierto = null;
  quitarEscucha();
  panel.remove();
  alCerrar?.();
  if (devolverFoco) origen?.focus?.();
}

// registro: la fila tal como llegó de la API. columnas: las de la tabla, para reutilizar
// el título y el tipo de cada campo; los campos sin columna salen con su nombre tal cual.
export function abrirDetalle({ titulo, codigo, registro, columnas = [], procedencia, origen, alCerrar }) {
  cerrarDetalle(); // una sola burbuja a la vez

  const porClave = new Map(columnas.map((c) => [c.clave, c]));
  const campos = Object.keys(registro).map((clave) => {
    const col = porClave.get(clave);
    // En el detalle los códigos van completos: la abreviatura es solo para la celda.
    // Sin columna, un campo "_en" es una fecha con hora (creado_en, anulado_en).
    const definicion = col ? (col.tipo === "codigo" ? {} : col) : { tipo: clave.endsWith("_en") ? "fechahora" : undefined };
    const texto = formatearValor(registro[clave], definicion);
    return el(
      "div",
      { class: "campo" },
      el("dt", {}, col?.titulo ?? titularClave(clave)),
      el("dd", { class: texto === SIN_DATO ? "sin-dato" : "" }, texto),
    );
  });

  const cerrar = el("button", { type: "button", class: "boton boton-sec", onclick: () => cerrarDetalle({ devolverFoco: true }) }, "Cerrar");
  const idTitulo = "detalle-titulo";
  const panel = el(
    "aside",
    { class: "detalle", role: "dialog", "aria-modal": "false", "aria-labelledby": idTitulo },
    el(
      "header",
      { class: "detalle-cabecera" },
      el("div", {}, el("h2", { id: idTitulo }, titulo), codigo && el("p", { class: "sin-dato" }, codigo)),
      cerrar,
    ),
    el("dl", { class: "campos" }, ...campos),
    procedencia && el("p", { class: "procedencia" }, procedencia),
  );

  const alTeclear = (e) => {
    if (e.key === "Escape") cerrarDetalle({ devolverFoco: true });
  };
  const alHacerClic = (e) => {
    if (!panel.contains(e.target) && !e.target.closest?.("[data-abre-detalle]")) cerrarDetalle();
  };
  document.addEventListener("keydown", alTeclear);
  document.addEventListener("click", alHacerClic);

  document.body.append(panel);
  abierto = {
    panel,
    alCerrar,
    origen,
    quitarEscucha: () => {
      document.removeEventListener("keydown", alTeclear);
      document.removeEventListener("click", alHacerClic);
    },
  };
  cerrar.focus();
}
