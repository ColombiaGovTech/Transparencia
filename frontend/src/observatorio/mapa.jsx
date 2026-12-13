// Mapa público de zonas (issue #20, ADR 0009): Leaflet sobre OpenStreetMap, zonas hexagonales en
// grises por clase con cortes escritos, supresión rotulada y atribución visible. Sin marcadores
// por negocio: las únicas coordenadas son los vértices de las zonas (CA-12). La geometría llega
// aparte de las cifras y se une por identificador solo si su versión es la del corte (CL-7).
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useRef, useState } from "react";
import { Boton } from "../comun/ui/boton.jsx";
import { cn } from "../comun/ui/cn.js";
import { CLASES, claseDe, DATO_PROTEGIDO, textoDeCifra, tipoDeCifra } from "./cifras-datos.js";

function estilo(valor) {
  const tipo = tipoDeCifra(valor);
  const clase = claseDe(valor);
  return {
    color: "#171919",
    weight: 1.5,
    fillOpacity: tipo === "numero" ? 0.6 : 0.15,
    fillColor: clase?.relleno ?? "#ffffff",
    dashArray: tipo === "numero" ? null : "4 4",
  };
}

export default function Mapa({ geojson, zonas, metrica, ciudad, seleccion, alSeleccionar }) {
  const nodo = useRef(null);
  const mapa = useRef(null);
  const capa = useRef(null);
  const [ampliado, setAmpliado] = useState(false);

  useEffect(() => {
    const m = L.map(nodo.current, { scrollWheelZoom: false, zoomControl: true });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">colaboradores de OpenStreetMap</a>',
    }).addTo(m);
    L.control.scale({ imperial: false }).addTo(m);
    mapa.current = m;
    return () => m.remove();
  }, []);

  useEffect(() => {
    const m = mapa.current;
    if (!m || !geojson) return;
    capa.current?.remove();
    const porCodigo = new Map(zonas.map((z) => [z.zona_codigo, z]));
    capa.current = L.geoJSON(geojson, {
      style: (f) => estilo(porCodigo.get(f.properties.zona_codigo)?.[metrica.clave]),
      onEachFeature: (f, layer) => {
        const zona = porCodigo.get(f.properties.zona_codigo);
        const valor = zona?.[metrica.clave];
        layer.bindTooltip(`${f.properties.zona_codigo}: ${textoDeCifra(valor)}`, { sticky: true });
        layer.on("click", () => alSeleccionar(f.properties.zona_codigo));
      },
    }).addTo(m);
    const limites = capa.current.getBounds();
    if (limites.isValid()) m.fitBounds(limites, { padding: [12, 12] });
  }, [geojson, zonas, metrica, alSeleccionar]);

  useEffect(() => {
    capa.current?.eachLayer((layer) => {
      const elegida = layer.feature?.properties.zona_codigo === seleccion;
      layer.setStyle({ weight: elegida ? 4 : 1.5 });
      if (elegida) layer.bringToFront();
    });
  }, [seleccion, geojson, zonas, metrica]);

  useEffect(() => {
    setTimeout(() => mapa.current?.invalidateSize(), 0); // al ampliar o reducir, Leaflet recalcula
    if (!ampliado) return undefined;
    const alTeclear = (e) => e.key === "Escape" && setAmpliado(false);
    document.addEventListener("keydown", alTeclear);
    return () => document.removeEventListener("keydown", alTeclear);
  }, [ampliado]);

  return (
    <figure className={cn("m-0", ampliado && "fixed inset-0 z-50 flex flex-col bg-panel p-4")}>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <figcaption className="text-sm font-semibold">
          {metrica.titulo} por zona, {ciudad}
        </figcaption>
        <Boton variante="secundario" onClick={() => setAmpliado((a) => !a)} aria-pressed={ampliado}>
          {ampliado ? "Reducir mapa" : "Ampliar mapa"}
        </Boton>
      </div>
      <div
        ref={nodo}
        role="region"
        aria-label={`Mapa de ${metrica.titulo.toLowerCase()} por zona en ${ciudad}. La tabla de abajo tiene las mismas cifras.`}
        className={cn("w-full border border-regla", ampliado ? "flex-1" : "h-[26rem]")}
      />
      <ul className="m-0 mt-2 flex list-none flex-wrap gap-x-5 gap-y-1 p-0 text-xs" aria-label="Leyenda del mapa">
        {CLASES.map((c) => (
          <li key={c.etiqueta} className="flex items-center gap-2">
            <span aria-hidden="true" className="inline-block size-4 border border-tinta" style={{ background: c.relleno, opacity: 0.85 }} />
            {c.etiqueta}
          </li>
        ))}
        <li className="flex items-center gap-2">
          <span aria-hidden="true" className="inline-block size-4 border border-dashed border-tinta bg-panel" />
          menos de 5 o {DATO_PROTEGIDO.toLowerCase()}
        </li>
      </ul>
    </figure>
  );
}
