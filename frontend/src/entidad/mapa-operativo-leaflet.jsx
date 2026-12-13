// Mapa de las entregas de la organización (issue #21): cada entrega en el punto de su negocio,
// con su estado escrito. Vive en el área de la entidad y se carga aparte: nunca va en la vista
// pública (CA-2). La entidad ve la ubicación de los negocios de su padrón y de nadie más.
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useRef, useState } from "react";
import { Boton } from "../comun/ui/boton.jsx";
import { cn } from "../comun/ui/cn.js";

// Forma y relleno distintos por grupo: el color nunca es el único canal (el estado va escrito).
const ESTILOS = {
  pendientes: { color: "#171919", fillColor: "#ffffff", radius: 7, dashArray: "3 3" },
  reportadas: { color: "#171919", fillColor: "#a3a7a7", radius: 7 },
  confirmadas: { color: "#171919", fillColor: "#171919", radius: 7 },
  fallidas: { color: "#a52a36", fillColor: "#fff3f4", radius: 9, weight: 3 },
};

export default function MapaOperativo({ items, seleccion, alSeleccionar }) {
  const nodo = useRef(null);
  const mapa = useRef(null);
  const capa = useRef(null);
  const encuadrado = useRef(false);
  const [ampliado, setAmpliado] = useState(false);

  useEffect(() => {
    const m = L.map(nodo.current, { scrollWheelZoom: false });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a>',
    }).addTo(m);
    L.control.scale({ imperial: false }).addTo(m);
    m.setView([3.4516, -76.532], 13);
    mapa.current = m;
    return () => m.remove();
  }, []);

  useEffect(() => {
    const m = mapa.current;
    if (!m) return;
    capa.current?.remove();
    const grupo = L.featureGroup();
    for (const x of items) {
      if (!x.punto) continue;
      const marca = L.circleMarker([x.punto.lat, x.punto.lon], { weight: 2, fillOpacity: 0.9, ...ESTILOS[x.grupo] });
      marca.bindTooltip(`${x.etiqueta} · ${x.negocio ?? "negocio"} · ${x.jornada}`, { sticky: true });
      marca.on("click", () => alSeleccionar(x.id));
      marca.traza = x.id;
      grupo.addLayer(marca);
    }
    grupo.addTo(m);
    capa.current = grupo;
    // Se encuadra una vez: una actualización por sondeo no le mueve el mapa a quien lo recorre.
    if (!encuadrado.current && grupo.getLayers().length) {
      m.fitBounds(grupo.getBounds(), { padding: [24, 24], maxZoom: 16 });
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
    <figure className={cn("m-0", ampliado && "fixed inset-0 z-50 flex flex-col bg-panel p-4")}>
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
        className={cn("w-full border border-regla", ampliado ? "flex-1" : "h-[28rem]")}
      />
      <ul className="m-0 mt-2 flex list-none flex-wrap gap-x-5 gap-y-1 p-0 text-xs" aria-label="Leyenda del mapa">
        <li className="flex items-center gap-2"><span aria-hidden="true" className="inline-block size-3.5 rounded-pildora border-2 border-dashed border-tinta bg-panel" />Pendiente</li>
        <li className="flex items-center gap-2"><span aria-hidden="true" className="inline-block size-3.5 rounded-pildora border-2 border-tinta" style={{ background: "#a3a7a7" }} />Reportada</li>
        <li className="flex items-center gap-2"><span aria-hidden="true" className="inline-block size-3.5 rounded-pildora border-2 border-tinta bg-tinta" />Confirmada</li>
        <li className="flex items-center gap-2"><span aria-hidden="true" className="inline-block size-4 rounded-pildora border-[3px] border-alarma bg-alarma-fondo" />Fallida (observada o cancelada)</li>
      </ul>
    </figure>
  );
}
