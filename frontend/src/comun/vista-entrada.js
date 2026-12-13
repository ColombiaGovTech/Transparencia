// Pantalla de entrada de la sesión SIMULADA: se escoge una persona ficticia de la semilla.
// Cuando el issue #12 traiga el inicio de sesión real, esta pantalla se reemplaza por el
// formulario de ingreso (junto con sesion.js y personas-ficticias.js); las áreas no cambian.
import { el } from "./dom.js";
import { nombreDeRol } from "./marco.js";
import { iniciarSesion, personasDisponibles } from "./sesion.js";

export function montarEntrada(contenedor, { aviso, alEntrar }) {
  document.title = "Entrada · TRAZA";
  const lista = personasDisponibles().map((p) =>
    el(
      "li",
      {},
      el(
        "button",
        {
          type: "button",
          class: "persona-opcion",
          onclick: () => {
            if (iniciarSesion(p.id)) alEntrar();
          },
        },
        el("span", { class: "persona-nombre" }, p.nombre),
        el("span", { class: "persona-detalle" }, `${nombreDeRol(p.rol)} · ${p.organizacion}`),
        el("span", { class: "persona-entrar", "aria-hidden": "true" }, "Entrar →"),
      ),
    ),
  );

  contenedor.append(
    el(
      "section",
      { "aria-labelledby": "titulo-pagina" },
      el("h1", { id: "titulo-pagina" }, "Entra como una persona ficticia"),
      el(
        "p",
        { class: "lead" },
        "Esta versión usa una sesión simulada: cada persona ve solo lo que su rol permite en la API.",
      ),
      aviso && el("p", { class: "error-titulo", role: "alert" }, aviso),
      el("ul", { class: "personas" }, ...lista),
    ),
  );
}
