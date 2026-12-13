// Marco de toda pantalla: franja negra con el nombre, el rótulo de sesión simulada y la
// persona; menú lateral plegable que recuerda su estado; y el contenido.
// La franja con el rótulo está en TODAS las pantallas, también en la entrada.
import { el } from "./dom.js";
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

// areas: las que la persona puede ver. actual: { areaId, paginaId } para marcar el enlace.
// Devuelve { contenido }, el <main> donde la página dibuja.
export function montarMarco(raiz, { sesion, areas = [], actual = {} }) {
  const conMenu = Boolean(sesion);
  const escritorio = window.matchMedia?.(ES_ESCRITORIO).matches ?? true;
  let plegado = escritorio ? menuPlegadoGuardado() : true; // en celular el menú es un cajón, cerrado al llegar

  const cuerpo = el("div", { class: "cuerpo" });
  const contenido = el("main", { id: "contenido", tabindex: "-1" });

  const botonMenu = conMenu
    ? el("button", { type: "button", class: "boton-franja", "aria-controls": "menu", "aria-expanded": String(!plegado), onclick: alternarMenu }, "Menú")
    : null;

  function alternarMenu() {
    plegado = !plegado;
    aplicarMenu();
    if (window.matchMedia?.(ES_ESCRITORIO).matches) guardarMenuPlegado(plegado);
  }

  function aplicarMenu() {
    cuerpo.classList.toggle("menu-cerrado", plegado);
    botonMenu?.setAttribute("aria-expanded", String(!plegado));
  }

  const franja = el(
    "header",
    { class: "franja" },
    botonMenu,
    el("span", { class: "marca" }, "TRAZA"),
    el("span", { class: "rotulo" }, ROTULO),
    sesion && el("span", { class: "persona" }, `${sesion.nombre} · ${nombreDeRol(sesion.rol)}`),
  );

  let menu = null;
  if (conMenu) {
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
    menu = el(
      "nav",
      { id: "menu", class: "menu", "aria-label": "Áreas de trabajo" },
      ...grupos,
      el(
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
      ),
    );
  }

  cuerpo.append(...[menu, contenido].filter(Boolean));
  aplicarMenu();
  if (!conMenu) cuerpo.classList.add("menu-cerrado");

  raiz.append(el("a", { class: "saltar", href: "#contenido", onclick: (e) => { e.preventDefault(); contenido.focus(); } }, "Saltar al contenido"), franja, cuerpo);
  return { contenido };
}
