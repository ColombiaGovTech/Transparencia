// Enrutador por hash: #/AREA/PAGINA. Funciona en Cloudflare Pages sin reglas de redirección.
// Cada área es un objeto { id, titulo, roles, paginas, publica? } (ver README) y cada página,
// { ruta, titulo, montar(contenedor, { senal }) }.
//
// Un área pública (`publica: true`) se ve sin sesión. Las demás exigen sesión y el enrutador
// muestra a cada rol solo las suyas. Es una comodidad de la interfaz, NO una barrera: lo que
// protege el dato es la API y las políticas en la base.
import { el } from "./dom.js";
import { ENTORNO } from "./entorno.js";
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

// Lleva la barra de direcciones a la primera página del área, sin agregar una entrada al historial.
function irA(area) {
  window.history.replaceState(null, "", `#/${area.id}/${area.paginas[0].ruta}`);
  return [area.id, area.paginas[0].ruta];
}

export function iniciar(raiz, areas) {
  let control = null;
  let primera = true;

  function pintar() {
    control?.abort(); // cancela lo que la pantalla anterior seguía esperando
    control = new AbortController();
    raiz.replaceChildren();

    const sesion = sesionActual();
    const visibles = areas.filter((a) => a.publica || (sesion && a.roles.includes(sesion.rol)));
    let [areaId, paginaId] = partesDelHash();

    if (!sesion) {
      // Sin sesión solo se llega a lo público y a la entrada; cualquier otra ruta va a la portada pública.
      const esPublica = areas.some((a) => a.id === areaId && a.publica);
      if (areaId !== "entrada" && !esPublica) {
        const portada = areas.find((a) => a.publica);
        if (portada) [areaId, paginaId] = irA(portada);
        else {
          window.history.replaceState(null, "", ENTRADA);
          areaId = "entrada";
        }
      }
      if (areaId === "entrada") {
        const { contenido } = montarMarco(raiz, { sesion: null, areas: visibles, actual: { areaId: "entrada" } });
        montarEntrada(contenido, {
          aviso: tomarAviso(),
          alEntrar: () => {
            window.location.hash = "#/";
          },
        });
        primera = false;
        return;
      }
    } else if (!areaId || areaId === "entrada") {
      // Con sesión, sin ruta (o desde la entrada) se va a la primera área de su rol; si no tiene, a lo público.
      const inicio = visibles.find((a) => !a.publica) ?? visibles[0];
      if (inicio) [areaId, paginaId] = irA(inicio);
    }

    const area = areas.find((a) => a.id === areaId);
    const pagina = area?.paginas.find((p) => p.ruta === (paginaId ?? area.paginas[0].ruta));
    const { contenido } = montarMarco(raiz, { sesion, areas: visibles, actual: { areaId, paginaId: pagina?.ruta } });

    if (!area || !pagina) {
      mensaje(contenido, "No existe esa pantalla", "Escoge una del menú.");
    } else if (!area.publica && !area.roles.includes(sesion?.rol)) {
      mensaje(contenido, "Esta área no es de tu rol", "Escoge una del menú, o cambia de persona.");
    } else {
      document.title = `${pagina.titulo} · TRAZA${ENTORNO === "production" ? "" : ` (${ENTORNO})`}`;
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
