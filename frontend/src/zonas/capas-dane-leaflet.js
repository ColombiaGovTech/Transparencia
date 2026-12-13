// Capas de zonas DANE sobre un mapa de Leaflet que ya tiene su selector de capas (L.control.layers).
// Las usan el mapa del observatorio y el mapa operativo de la entidad. Las cuatro capas de zona
// (prioridad, negocios, pobreza multidimensional y daño del sismo) comparten la misma malla de
// hexágonos de 400 m: se muestra una a la vez, porque dos rellenos superpuestos no se leen. El
// límite municipal se enciende aparte. Las zonas van en un panel por debajo de los marcadores.
import L from "leaflet";
import { CAPAS, estiloDeZona, textoDeZonaEnCapa } from "./capas-dane.js";

function rotulo(texto) {
  const span = document.createElement("span");
  span.textContent = texto; // texto plano: lo que llega de un archivo nunca se interpreta como HTML
  return span;
}

function paneles(mapa) {
  if (!mapa.getPane("zonas-dane")) {
    mapa.createPane("zonas-dane");
    mapa.getPane("zonas-dane").style.zIndex = 380; // debajo de los marcadores (400)
  }
  if (!mapa.getPane("limite-dane")) {
    mapa.createPane("limite-dane");
    mapa.getPane("limite-dane").style.zIndex = 370;
    mapa.getPane("limite-dane").style.pointerEvents = "none";
  }
}

// Devuelve { quitar, limites }. `activa` es la capa que arranca encendida (o null para ninguna);
// `alCambiar(clave | null)` avisa cuál quedó encendida, para que la leyenda coincida con el mapa.
export function agregarCapasDane(mapa, selector, { prioridad, datos, limite }, { activa = null, alCambiar = () => {} } = {}) {
  paneles(mapa);
  const capas = new Map();
  let encendida = null;
  const marcar = (clave) => {
    encendida = clave;
    alCambiar(clave);
  };

  for (const capa of CAPAS) {
    const hexagonos = L.geoJSON(prioridad, {
      pane: "zonas-dane",
      style: (f) => estiloDeZona(capa.clave, f.properties, datos?.zonas?.[f.properties.zona]),
      onEachFeature: (f, layer) => {
        layer.bindTooltip(rotulo(textoDeZonaEnCapa(capa.clave, f.properties, datos?.zonas?.[f.properties.zona])), { sticky: true });
        // Las zonas no son paradas de Tab: la leyenda con zonas por clase es la lectura sin mapa.
        layer.on("add", () => layer.getElement?.()?.setAttribute("tabindex", "-1"));
      },
    });
    capas.set(capa.clave, hexagonos);
    selector.addOverlay(hexagonos, capa.titulo);
  }

  // Una capa de zona a la vez. Se apagan las demás después del clic: Leaflet vuelve a recorrer sus
  // casillas al terminar y, si se quitan en medio, vuelve a encender la que se acaba de apagar.
  let vigente = true;
  const alAgregar = (e) => {
    const clave = [...capas].find(([, c]) => c === e.layer)?.[0];
    if (!clave) return;
    marcar(clave);
    setTimeout(() => {
      if (!vigente) return;
      for (const [otra, c] of capas) if (otra !== clave && mapa.hasLayer(c)) mapa.removeLayer(c);
    }, 0);
  };
  const alQuitar = (e) => {
    const clave = [...capas].find(([, c]) => c === e.layer)?.[0];
    if (clave && clave === encendida) marcar(null); // quitar por cambio de capa no apaga la nueva
  };
  mapa.on("overlayadd", alAgregar);
  mapa.on("overlayremove", alQuitar);

  let trazo = null;
  if (limite) {
    trazo = L.geoJSON(limite, {
      pane: "limite-dane",
      interactive: false,
      style: { color: "#171919", /* --tr-tinta */ weight: 2, opacity: 0.8, fill: false, dashArray: "6 4" },
    }).addTo(mapa);
    selector.addOverlay(trazo, "Límite municipal (DANE)");
  }

  if (activa && capas.has(activa)) capas.get(activa).addTo(mapa);
  else marcar(null);

  return {
    limites: () => capas.get("prioridad").getBounds(),
    quitar() {
      vigente = false;
      mapa.off("overlayadd", alAgregar);
      mapa.off("overlayremove", alQuitar);
      for (const c of [...capas.values(), trazo]) {
        if (!c) continue;
        selector.removeLayer(c);
        c.remove();
      }
    },
  };
}
