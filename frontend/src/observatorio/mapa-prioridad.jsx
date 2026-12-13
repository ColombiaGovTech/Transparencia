// Mapa de prioridad territorial: hexágonos de 400 m de radio con datos públicos por manzana, sobre
// OpenStreetMap y con el límite municipal oficial. Es otra malla que la de las zonas de cifras
// (500 m): no se mezclan. Desde el selector de capas se enciende una capa de zona a la vez
// (prioridad, negocios, pobreza multidimensional o daño del sismo, zonas/capas-dane.js) y el
// límite municipal. Las zonas no son paradas de Tab; la leyenda y la tabla de la sección son la
// vía de teclado.
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useRef } from "react";
import { agregarCapasDane } from "../zonas/capas-dane-leaflet.js";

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

export default function MapaPrioridad({ geojson, limite, ciudad, datos, capaInicial = "prioridad", alCambiarCapa = () => {} }) {
  const nodo = useRef(null);
  const mapa = useRef(null);
  const selector = useRef(null);
  const capas = useRef(null);
  const encuadrada = useRef(null);
  const activa = useRef(capaInicial); // la capa encendida sobrevive a recargar las zonas
  const aviso = useRef(alCambiarCapa);
  aviso.current = alCambiarCapa;

  useEffect(() => {
    const m = L.map(nodo.current, { scrollWheelZoom: false });
    const base = fondos(18);
    base["Calles en gris"].addTo(m);
    selector.current = L.control.layers(base, {}, { collapsed: true, position: "topright" }).addTo(m);
    nombrarSelector(selector.current);
    L.control.scale({ imperial: false }).addTo(m);
    if (L.Browser.mobile || L.Browser.touch) {
      m.dragging.disable();
      m.touchZoom?.disable();
    }
    mapa.current = m;
    return () => {
      m.remove();
      mapa.current = null;
      selector.current = null;
      capas.current = null;
      encuadrada.current = null; // un mapa nuevo se encuadra de nuevo
    };
  }, []);

  useEffect(() => {
    const m = mapa.current;
    if (!m || !geojson) return undefined;
    capas.current = agregarCapasDane(m, selector.current, { prioridad: geojson, datos, limite }, {
      activa: activa.current,
      alCambiar: (clave) => {
        activa.current = clave;
        aviso.current(clave);
      },
    });
    // Se encuadra una vez por ciudad: recibir el límite o los valores nuevos no mueve el mapa.
    if (encuadrada.current !== geojson) {
      const limites = capas.current.limites();
      if (limites.isValid()) m.fitBounds(limites, { padding: [12, 12] });
      encuadrada.current = geojson;
    }
    return () => {
      capas.current?.quitar();
      capas.current = null;
    };
  }, [geojson, datos, limite]);

  return (
    <div className="relative h-[24rem] w-full border border-regla">
      <div
        ref={nodo}
        role="region"
        aria-label={`Mapa de prioridad territorial en ${ciudad}. La leyenda de abajo y la tabla de la sección tienen el resumen por zonas.`}
        style={{ position: "absolute", inset: 0 }}
      />
    </div>
  );
}
