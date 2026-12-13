// Mapa de prioridad territorial: hexágonos de 400 m de radio con datos públicos por manzana, sobre
// OpenStreetMap y con el límite municipal oficial. Es otra malla que la de las zonas de cifras
// (500 m): no se mezclan. Las zonas no son paradas de Tab; la tabla de la sección es la vía de teclado.
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useRef } from "react";
import { PRIORIDADES, textoDeZona } from "./prioridad-datos.js";

const ATRIBUCION = '&copy; <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a>';

function rotulo(texto) {
  const span = document.createElement("span");
  span.textContent = texto;
  return span;
}

export default function MapaPrioridad({ geojson, limite, ciudad }) {
  const nodo = useRef(null);
  const mapa = useRef(null);
  const capas = useRef([]);

  useEffect(() => {
    const m = L.map(nodo.current, { scrollWheelZoom: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 18, attribution: ATRIBUCION, className: "capa-gris" }).addTo(m);
    L.control.scale({ imperial: false }).addTo(m);
    if (L.Browser.mobile || L.Browser.touch) {
      m.dragging.disable();
      m.touchZoom?.disable();
    }
    mapa.current = m;
    return () => {
      m.remove();
      mapa.current = null;
    };
  }, []);

  useEffect(() => {
    const m = mapa.current;
    if (!m || !geojson) return undefined;
    const porValor = new Map(PRIORIDADES.map((p) => [p.valor, p]));
    const hexes = L.geoJSON(geojson, {
      style: (f) => {
        const p = porValor.get(f.properties.prioridad);
        return { color: "#0b6a9a", weight: 0.6, fillColor: p?.relleno ?? "#ffffff", fillOpacity: p?.opacidad ?? 0.2 };
      },
      onEachFeature: (f, layer) => {
        layer.bindTooltip(rotulo(textoDeZona(f.properties)), { sticky: true });
        layer.on("add", () => layer.getElement?.()?.setAttribute("tabindex", "-1"));
      },
    }).addTo(m);
    capas.current = [hexes];
    const limites = hexes.getBounds();
    if (limites.isValid()) m.fitBounds(limites, { padding: [12, 12] });
    return () => {
      for (const c of capas.current) c.remove();
      capas.current = [];
    };
  }, [geojson]);

  // El límite llega aparte y no vuelve a dibujar ni a encuadrar las zonas.
  useEffect(() => {
    const m = mapa.current;
    if (!m || !limite) return undefined;
    const trazo = L.geoJSON(limite, { interactive: false, style: { color: "#1c2b2a", weight: 2, opacity: 0.8, fill: false, dashArray: "6 4" } }).addTo(m);
    return () => trazo.remove();
  }, [limite]);

  return (
    <div className="relative h-[24rem] w-full border border-regla">
      <div
        ref={nodo}
        role="region"
        aria-label={`Mapa de prioridad territorial en ${ciudad}. La tabla de la sección tiene el resumen por prioridad.`}
        style={{ position: "absolute", inset: 0 }}
      />
    </div>
  );
}
