// Enrutador por hash: #/AREA/PAGINA. Funciona detrás de Nginx sin configurar rutas
// de servidor. Cada área es un objeto { id, titulo, roles, paginas } (ver README) y cada
// página, { ruta, titulo, montar(contenedor, { senal }) }.
//
// El enrutador decide quién ve qué área según el rol de la sesión. Es una comodidad de
// la interfaz, NO una barrera: lo que protege el dato es la API y las políticas en la base.
import { el } from "./dom.js";
import { montarMarco } from "./marco.js";
import { sesionActual, tomarAviso } from "./sesion.js";
import { montarEntrada } from "./vista-entrada.js";

const ENTRADA = "#/entrada";

function partesDelHash() {
  return window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
}

function mensaje(contenedor, titulo, texto) {
  contenedor.append(el("section", {}, el("h1", {}, titulo), el("p", {}, texto)));
  document.title = `${titulo} · TRAZA`;
}

export function iniciar(raiz, areas) {
  let control = null;
  let primera = true;

  function pintar() {
    control?.abort(); // cancela lo que la pantalla anterior seguía esperando
    control = new AbortController();
    raiz.replaceChildren();

    const sesion = sesionActual();
    if (!sesion) {
      if (window.location.hash !== ENTRADA) window.history.replaceState(null, "", ENTRADA);
      const { contenido } = montarMarco(raiz, { sesion: null });
      montarEntrada(contenido, {
        aviso: tomarAviso(),
        alEntrar: () => {
          window.location.hash = "#/";
        },
      });
      primera = false;
      return;
    }

    const visibles = areas.filter((a) => a.roles.includes(sesion.rol));
    let [areaId, paginaId] = partesDelHash();

    // Sin ruta (o desde la entrada) se va a la primera página del área que le toca a su rol.
    if (!areaId || areaId === "entrada") {
      const inicio = visibles[0];
      if (inicio) {
        areaId = inicio.id;
        paginaId = inicio.paginas[0].ruta;
        window.history.replaceState(null, "", `#/${areaId}/${paginaId}`);
      }
    }

    const area = areas.find((a) => a.id === areaId);
    const pagina = area?.paginas.find((p) => p.ruta === (paginaId ?? area.paginas[0].ruta));
    const { contenido } = montarMarco(raiz, { sesion, areas: visibles, actual: { areaId, paginaId: pagina?.ruta } });

    if (!area || !pagina) {
      mensaje(contenido, "No existe esa pantalla", "Escoge una del menú.");
    } else if (!area.roles.includes(sesion.rol)) {
      mensaje(contenido, "Esta área no es de tu rol", "Escoge una del menú, o cambia de persona.");
    } else {
      document.title = `${pagina.titulo} · TRAZA`;
      try {
        pagina.montar(contenido, { senal: control.signal });
      } catch (error) {
        console.error(error);
        mensaje(contenido, "La pantalla no pudo abrirse", "Vuelve a intentar; si sigue igual, informa el nombre de la pantalla.");
      }
    }

    if (!primera) contenido.focus({ preventScroll: true }); // quien usa lector de pantalla oye el cambio
    primera = false;
  }

  window.addEventListener("hashchange", pintar);
  pintar();
}
