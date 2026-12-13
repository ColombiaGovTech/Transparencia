// Marco de toda pantalla: franja negra con el nombre, el rótulo de sesión simulada, el entorno
// (si no es producción) y la persona; menú lateral plegable que recuerda su estado; y el contenido.
// La franja con el rótulo está en TODAS las pantallas, también en la entrada y en lo público.
import { el } from "./dom.js";
import { ENTORNO } from "./entorno.js";
import { cerrarSesion, ROTULO } from "./sesion.js";

const LLAVE_MENU = "traza.menu-plegado";
const ES_ESCRITORIO = "(min-width: 48em)";

const ROLES = {
  comerciante: "Comerciante",
  entregador: "Entregador",
  entidad: "Entidad",
  admin: "Administración de la entidad",
};
export const nombreDeRol = (rol) => ROLES[rol] ?? rol;

function menuPlegadoGuardado() {
  try {
    return localStorage.getItem(LLAVE_MENU) === "1";
  } catch {
    return false;
  }
}

function guardarMenuPlegado(plegado) {
  try {
    localStorage.setItem(LLAVE_MENU, plegado ? "1" : "0");
  } catch {
    /* sin almacenamiento: no se recuerda */
  }
}

// areas: las que la persona puede ver (sin sesión, las públicas). actual: { areaId, paginaId }
// para marcar el enlace. Devuelve { contenido }, el <main> donde la página dibuja.
export function montarMarco(raiz, { sesion, areas = [], actual = {} }) {
  const escritorio = window.matchMedia?.(ES_ESCRITORIO).matches ?? true;
  let plegado = escritorio ? menuPlegadoGuardado() : true; // en celular el menú es un cajón, cerrado al llegar

  const cuerpo = el("div", { class: "cuerpo" });
  const contenido = el("main", { id: "contenido", tabindex: "-1" });

  const botonMenu = el(
    "button",
    { type: "button", class: "boton-franja", "aria-controls": "menu", "aria-expanded": String(!plegado), onclick: alternarMenu },
    "Menú",
  );

  function alternarMenu() {
    plegado = !plegado;
    aplicarMenu();
    if (window.matchMedia?.(ES_ESCRITORIO).matches) guardarMenuPlegado(plegado);
  }

  function aplicarMenu() {
    cuerpo.classList.toggle("menu-cerrado", plegado);
    botonMenu.setAttribute("aria-expanded", String(!plegado));
  }

  const franja = el(
    "header",
    { class: "franja" },
    botonMenu,
    el("span", { class: "marca" }, "TRAZA"),
    el("span", { class: "rotulo" }, ROTULO),
    ENTORNO !== "production" && el("span", { class: "rotulo" }, `Entorno: ${ENTORNO}`),
    sesion && el("span", { class: "persona" }, `${sesion.nombre} · ${nombreDeRol(sesion.rol)}`),
  );

  const grupos = areas.map((area) =>
    el(
      "section",
      { class: "menu-grupo" },
      el("h2", { class: "antetitulo" }, area.titulo),
      el(
        "ul",
        {},
        ...area.paginas.map((p) =>
          el(
            "li",
            {},
            el(
              "a",
              {
                href: `#/${area.id}/${p.ruta}`,
                "aria-current": area.id === actual.areaId && p.ruta === actual.paginaId ? "page" : false,
                onclick: () => {
                  if (!window.matchMedia?.(ES_ESCRITORIO).matches) {
                    plegado = true;
                    aplicarMenu();
                  }
                },
              },
              p.titulo,
            ),
          ),
        ),
      ),
    ),
  );

  // Con sesión, el botón cambia de persona; sin sesión, un enlace lleva a la entrada.
  const accionDeSesion = sesion
    ? el(
        "button",
        {
          type: "button",
          class: "boton boton-sec cambiar",
          onclick: () => {
            cerrarSesion();
            window.location.hash = "#/entrada";
          },
        },
        "Cambiar de persona",
      )
    : actual.areaId !== "entrada" && el("a", { class: "boton boton-sec cambiar", href: "#/entrada" }, "Entrar");

  const menu = el("nav", { id: "menu", class: "menu", "aria-label": "Áreas de trabajo" }, ...grupos, accionDeSesion);

  cuerpo.append(menu, contenido);
  aplicarMenu();

  raiz.append(el("a", { class: "saltar", href: "#contenido", onclick: (e) => { e.preventDefault(); contenido.focus(); } }, "Saltar al contenido"), franja, cuerpo);
  return { contenido };
}
