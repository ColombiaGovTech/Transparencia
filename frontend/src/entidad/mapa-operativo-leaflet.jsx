// Mapa de las entregas de la organización (issue #21): cada entrega en el punto de su negocio,
// con su estado escrito. Vive en el área de la entidad y se carga aparte: nunca va en la vista
// pública (CA-2). La entidad ve la ubicación de los negocios de su padrón y de nadie más.
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useRef, useState } from "react";
import { Boton } from "../comun/ui/boton.jsx";
import { cn } from "../comun/ui/cn.js";
import { agregarCapasDane } from "../zonas/capas-dane-leaflet.js";
import { LeyendaDeCapas } from "../zonas/leyenda-capas.jsx";

// Fondos del selector de capas: las mismas teselas de OpenStreetMap (ADR 0009), en gris para que
// los datos en cielo se lean primero, o a color. Sin satélite: el ADR no lo admite.
const ATRIBUCION = '&copy; <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a>';
// El botón que despliega el selector llega de Leaflet con título en inglés y sin nombre accesible.
function nombrarSelector(control) {
  const boton = control.getContainer().querySelector(".leaflet-control-layers-toggle");
  boton?.setAttribute("aria-label", "Capas del mapa");
  boton?.setAttribute("title", "Capas del mapa");
}

function fondos(maxZoom) {
  const url = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
  return {
    "Calles en gris": L.tileLayer(url, { maxZoom, attribution: ATRIBUCION, className: "capa-gris" }),
    "Calles a color": L.tileLayer(url, { maxZoom, attribution: ATRIBUCION }),
  };
}

const NOMBRES = { pendientes: "Pendientes", reportadas: "Reportadas", confirmadas: "Confirmadas", fallidas: "Fallidas (observadas o canceladas)" };

// Forma y relleno distintos por grupo: el color nunca es el único canal (el estado va escrito).
const ESTILOS = {
  pendientes: { color: "#171919", fillColor: "#ffffff", radius: 7, dashArray: "3 3" },
  reportadas: { color: "#0b6a9a", fillColor: "#eaf6fd", radius: 7 },
  confirmadas: { color: "#0b6a9a", fillColor: "#3d9bd1", radius: 7 },
  fallidas: { color: "#a52a36", fillColor: "#fff3f4", radius: 9, weight: 3 },
};

// `zonas` trae las capas DANE de una ciudad ({ ciudad, prioridad, datos, limite }): se encienden desde
// el mismo selector que las entregas, y arrancan apagadas para que las entregas se lean primero.
export default function MapaOperativo({ items, seleccion, alSeleccionar, zonas }) {
  const nodo = useRef(null);
  const mapa = useRef(null);
  const capa = useRef(null);
  const grupos = useRef({});
  const encuadrado = useRef(false);
  const selector = useRef(null);
  const capasDeZona = useRef(null);
  const capaEncendida = useRef(null); // sobrevive a recargar las zonas o cambiar de ciudad
  const ciudadEncuadrada = useRef(null);
  const [capaActiva, setCapaActiva] = useState(null);
  const [ampliado, setAmpliado] = useState(false);

  useEffect(() => {
    const m = L.map(nodo.current, { scrollWheelZoom: false });
    const base = fondos(19);
    base["Calles en gris"].addTo(m);
    // Una capa por grupo de entregas, todas encendidas al llegar; se apagan desde el selector.
    for (const [clave, nombre] of Object.entries(NOMBRES)) {
      grupos.current[clave] = L.featureGroup().addTo(m);
      grupos.current[clave].nombre = nombre;
    }
    const capas = Object.fromEntries(Object.values(grupos.current).map((g) => [g.nombre, g]));
    selector.current = L.control.layers(base, capas, { collapsed: true, position: "topright" }).addTo(m);
    nombrarSelector(selector.current);
    L.control.scale({ imperial: false }).addTo(m);
    m.setView([3.4516, -76.532], 13);
    mapa.current = m;
    return () => {
      m.remove();
      mapa.current = null;
      selector.current = null;
      capasDeZona.current = null;
      ciudadEncuadrada.current = null;
    };
  }, []);

  // Capas DANE de la ciudad elegida. Cambiar de ciudad encuadra sus zonas; recibir los valores o el
  // límite después de las zonas no mueve el mapa.
  const { prioridad, datos, limite, ciudad } = zonas ?? {};
  useEffect(() => {
    const m = mapa.current;
    if (!m || !prioridad) return undefined;
    capasDeZona.current = agregarCapasDane(m, selector.current, { prioridad, datos, limite }, {
      activa: capaEncendida.current,
      alCambiar: (clave) => {
        capaEncendida.current = clave;
        setCapaActiva(clave);
      },
    });
    if (ciudadEncuadrada.current && ciudadEncuadrada.current !== ciudad) {
      const limites = capasDeZona.current.limites();
      if (limites.isValid()) m.fitBounds(limites, { padding: [24, 24] });
    }
    ciudadEncuadrada.current = ciudad;
    return () => {
      capasDeZona.current?.quitar();
      capasDeZona.current = null;
    };
  }, [prioridad, datos, limite, ciudad]);

  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    for (const g of Object.values(grupos.current)) g.clearLayers();
    const todas = L.featureGroup();
    for (const x of items) {
      if (!x.punto) continue;
      const marca = L.circleMarker([x.punto.lat, x.punto.lon], { weight: 2, fillOpacity: 0.9, ...ESTILOS[x.grupo] });
      marca.bindTooltip(`${x.etiqueta} · ${x.negocio ?? "negocio"} · ${x.jornada}`, { sticky: true });
      marca.on("click", () => alSeleccionar(x.id));
      marca.traza = x.id;
      grupos.current[x.grupo]?.addLayer(marca);
      todas.addLayer(marca);
    }
    capa.current = todas;
    // Se encuadra una vez: una actualización por sondeo no le mueve el mapa a quien lo recorre.
    if (!encuadrado.current && todas.getLayers().length) {
      m.fitBounds(todas.getBounds(), { padding: [24, 24], maxZoom: 16 });
      encuadrado.current = true;
    }
  }, [items, alSeleccionar]);

  useEffect(() => {
    capa.current?.eachLayer((marca) => marca.setStyle({ weight: marca.traza === seleccion ? 5 : 2 }));
  }, [seleccion, items]);

  useEffect(() => {
    setTimeout(() => mapa.current?.invalidateSize(), 0);
    if (!ampliado) return undefined;
    const alTeclear = (e) => e.key === "Escape" && setAmpliado(false);
    document.addEventListener("keydown", alTeclear);
    return () => document.removeEventListener("keydown", alTeclear);
  }, [ampliado]);

  return (
    <figure className={cn("m-0", ampliado && "fixed inset-0 z-50 flex flex-col overflow-y-auto bg-panel p-4")}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <figcaption className="text-sm font-semibold">Entregas en el punto de cada negocio</figcaption>
        <Boton variante="secundario" onClick={() => setAmpliado((a) => !a)} aria-pressed={ampliado}>
          {ampliado ? "Reducir mapa" : "Ampliar mapa"}
        </Boton>
      </div>
      <div
        ref={nodo}
        role="region"
        aria-label="Mapa de las entregas de la organización. La lista de abajo tiene las mismas entregas."
        className={cn("w-full border border-regla", ampliado ? "min-h-0 flex-1" : "h-[28rem]")}
      />
      <ul className="m-0 mt-2 flex list-none flex-wrap gap-x-5 gap-y-1 p-0 text-xs" aria-label="Leyenda del mapa">
        <li className="flex items-center gap-2"><span aria-hidden="true" className="inline-block size-3.5 rounded-pildora border-2 border-dashed border-tinta bg-panel" />Pendiente</li>
        <li className="flex items-center gap-2"><span aria-hidden="true" className="inline-block size-3.5 rounded-pildora border-2 border-cielo-tinta bg-cielo-fondo" />Reportada</li>
        <li className="flex items-center gap-2"><span aria-hidden="true" className="inline-block size-3.5 rounded-pildora border-2 border-cielo-tinta bg-cielo-medio" />Confirmada</li>
        <li className="flex items-center gap-2"><span aria-hidden="true" className="inline-block size-4 rounded-pildora border-[3px] border-alarma bg-alarma-fondo" />Fallida (observada o cancelada)</li>
      </ul>
      <LeyendaDeCapas capa={capaActiva} geojson={prioridad} datos={datos} ciudad={ciudad ?? "la ciudad"} />
    </figure>
  );
}
