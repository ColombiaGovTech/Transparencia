// Mapa público de zonas (issue #20, ADR 0009): Leaflet sobre OpenStreetMap, zonas hexagonales en
// clases de cielo con cortes escritos, supresión rotulada y atribución visible. Sin marcadores
// por negocio: las únicas coordenadas son los vértices de las zonas (CA-12). La geometría llega
// aparte de las cifras y se une por identificador solo si su versión es la del corte (CL-7).
//
// Leaflet escribe sus propias clases en el nodo del mapa; ese nodo no lleva className de React,
// porque React lo reescribiría al ampliar y borraría leaflet-container. Las zonas no son paradas
// de Tab: la tabla de abajo tiene las mismas cifras y es la vía de teclado.
import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useId, useRef, useState } from "react";
import { Boton } from "../comun/ui/boton.jsx";
import { cn } from "../comun/ui/cn.js";
import { CLASES, claseDe, DATO_PROTEGIDO, textoDeCifra, tipoDeCifra } from "./cifras-datos.js";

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

const ENFOCABLES = 'a[href], button:not([disabled]), select, input, [tabindex]:not([tabindex="-1"])';

function estilo(valor) {
  const tipo = tipoDeCifra(valor);
  const clase = claseDe(valor);
  // Menos de 5, dato protegido y sin dato se distinguen por trazo y relleno, no solo por color.
  const NO_NUMERO = {
    menos: { fillColor: "#eaf6fd", fillOpacity: 0.7, dashArray: "4 4" },
    protegido: { fillColor: "#ffffff", fillOpacity: 0.5, dashArray: "1 5" },
    "sin-dato": { fillColor: "#ffffff", fillOpacity: 0, dashArray: "8 4" },
  };
  return {
    color: "#0b6a9a",
    weight: 1.5,
    fillOpacity: 0.6,
    fillColor: clase?.relleno ?? "#ffffff",
    dashArray: null,
    ...(tipo === "numero" ? {} : NO_NUMERO[tipo]),
  };
}

function rotulo(texto) {
  const span = document.createElement("span");
  span.textContent = texto; // texto plano: lo que llega de la API nunca se interpreta como HTML
  return span;
}

// En pantallas táctiles el mapa reducido deja pasar el deslizamiento a la página; ampliado, se
// arrastra y se pellizca. Con ratón, siempre se arrastra.
function ajustarTacto(m, ampliado) {
  const tactil = L.Browser.mobile || L.Browser.touch;
  const activo = !tactil || ampliado;
  for (const h of [m.dragging, m.touchZoom]) {
    if (!h) continue;
    if (activo) h.enable();
    else h.disable();
  }
}

export default function Mapa({ geojson, limite, zonas, metrica, ciudad, seleccion, alSeleccionar }) {
  const nodo = useRef(null);
  const figura = useRef(null);
  const boton = useRef(null);
  const abierto = useRef(false);
  const mapa = useRef(null);
  const capa = useRef(null);
  const rotulos = useRef(null);
  const selector = useRef(null);
  const contorno = useRef(null);
  const encuadrada = useRef(null);
  const [ampliado, setAmpliado] = useState(false);
  const idTitulo = useId();

  useEffect(() => {
    const m = L.map(nodo.current, { scrollWheelZoom: false, zoomControl: true });
    const base = fondos(18);
    base["Calles en gris"].addTo(m);
    selector.current = L.control.layers(base, {}, { collapsed: true, position: "topright" }).addTo(m);
    nombrarSelector(selector.current);
    L.control.scale({ imperial: false }).addTo(m);
    ajustarTacto(m, false);
    mapa.current = m;
    return () => {
      m.remove();
      mapa.current = null;
      capa.current = null;
      rotulos.current = null;
      selector.current = null;
      encuadrada.current = null; // un mapa nuevo se encuadra de nuevo
    };
  }, []);

  useEffect(() => {
    const m = mapa.current;
    if (!m || !geojson) return;
    const veiaRotulos = rotulos.current ? m.hasLayer(rotulos.current) : false;
    for (const vieja of [capa.current, rotulos.current]) {
      if (!vieja) continue;
      selector.current?.removeLayer(vieja);
      vieja.remove();
    }
    const porCodigo = new Map(zonas.map((z) => [z.zona_codigo, z]));
    capa.current = L.geoJSON(geojson, {
      style: (f) => estilo(porCodigo.get(f.properties.zona_codigo)?.[metrica.clave]),
      onEachFeature: (f, layer) => {
        const valor = porCodigo.get(f.properties.zona_codigo)?.[metrica.clave];
        layer.bindTooltip(rotulo(`${f.properties.zona_codigo}: ${textoDeCifra(valor)}`), { sticky: true });
        layer.on("click", () => alSeleccionar(f.properties.zona_codigo));
        // Leaflet dibuja la zona cuando el mapa ya tiene vista, que puede ser después de addTo.
        layer.on("add", () => layer.getElement?.()?.setAttribute("tabindex", "-1"));
      },
    }).addTo(m);
    // Capa opcional con el código de cada zona en su centro, para ubicarse sin pasar el cursor.
    rotulos.current = L.layerGroup(
      geojson.features.map((f) =>
        L.tooltip({ permanent: true, direction: "center", className: "rotulo-zona", interactive: false })
          .setLatLng(L.geoJSON(f).getBounds().getCenter())
          .setContent(rotulo(f.properties.zona_codigo)),
      ),
    );
    if (veiaRotulos) rotulos.current.addTo(m);
    selector.current?.addOverlay(capa.current, `${metrica.titulo} por zona`);
    selector.current?.addOverlay(rotulos.current, "Códigos de zona");
    // Se encuadra solo cuando cambia la geometría (otra ciudad), no al cambiar de cifra.
    if (encuadrada.current !== geojson) {
      const limites = capa.current.getBounds();
      if (limites.isValid()) m.fitBounds(limites, { padding: [12, 12] });
      encuadrada.current = geojson;
    }
  }, [geojson, zonas, metrica, alSeleccionar]);

  // Límite municipal oficial: solo un trazo, sin relleno ni interacción, debajo de las zonas.
  useEffect(() => {
    const m = mapa.current;
    if (!m) return undefined;
    if (!m.getPane("limite")) {
      m.createPane("limite");
      m.getPane("limite").style.zIndex = 350; // debajo de las zonas (400) y encima de las teselas
      m.getPane("limite").style.pointerEvents = "none";
    }
    if (!limite) return undefined;
    const trazo = L.geoJSON(limite, {
      pane: "limite",
      interactive: false,
      style: { color: "#1c2b2a", weight: 2, opacity: 0.8, fill: false, dashArray: "6 4" },
    }).addTo(m);
    contorno.current = trazo;
    selector.current?.addOverlay(trazo, "Límite municipal (DANE)");
    return () => {
      selector.current?.removeLayer(trazo);
      trazo.remove();
      contorno.current = null;
    };
  }, [limite]);

  useEffect(() => {
    capa.current?.eachLayer((layer) => {
      const elegida = layer.feature?.properties.zona_codigo === seleccion;
      layer.setStyle({ weight: elegida ? 4 : 1.5 });
      if (elegida) layer.bringToFront();
    });
  }, [seleccion, geojson, zonas, metrica]);

  useEffect(() => {
    const m = mapa.current;
    if (m) {
      ajustarTacto(m, ampliado);
      setTimeout(() => m.invalidateSize(), 0); // al ampliar o reducir, Leaflet recalcula
    }
    if (!ampliado) {
      if (abierto.current) boton.current?.focus(); // al cerrar, el foco vuelve a quien abrió
      abierto.current = false;
      return undefined;
    }
    abierto.current = true;
    // Ampliado es un diálogo: Esc lo cierra, Tab no sale de él y la página de atrás no se desplaza.
    const alTeclear = (e) => {
      if (e.key === "Escape") {
        setAmpliado(false);
        return;
      }
      if (e.key !== "Tab" || !figura.current) return;
      const enfocables = [...figura.current.querySelectorAll(ENFOCABLES)];
      if (enfocables.length === 0) return;
      const primero = enfocables[0];
      const ultimo = enfocables[enfocables.length - 1];
      if (!figura.current.contains(document.activeElement)) {
        e.preventDefault();
        primero.focus();
      } else if (e.shiftKey && document.activeElement === primero) {
        e.preventDefault();
        ultimo.focus();
      } else if (!e.shiftKey && document.activeElement === ultimo) {
        e.preventDefault();
        primero.focus();
      }
    };
    const desborde = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    document.addEventListener("keydown", alTeclear);
    return () => {
      document.body.style.overflow = desborde;
      document.removeEventListener("keydown", alTeclear);
    };
  }, [ampliado]);

  return (
    <figure
      ref={figura}
      role={ampliado ? "dialog" : undefined}
      aria-modal={ampliado || undefined}
      aria-labelledby={ampliado ? idTitulo : undefined}
      className={cn("isolate m-0", ampliado && "fixed inset-0 z-50 flex flex-col bg-panel p-4")}
    >
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <figcaption id={idTitulo} className="text-sm font-semibold">
          {metrica.titulo} por zona, {ciudad}
        </figcaption>
        <Boton ref={boton} variante="secundario" onClick={() => setAmpliado((a) => !a)}>
          {ampliado ? "Reducir mapa" : "Ampliar mapa"}
        </Boton>
      </div>
      <div className={cn("relative w-full border border-regla", ampliado ? "min-h-0 flex-1" : "h-[26rem]")}>
        <div
          ref={nodo}
          role="region"
          aria-label={`Mapa de ${metrica.titulo.toLowerCase()} por zona en ${ciudad}. La tabla de abajo tiene las mismas cifras.`}
          style={{ position: "absolute", inset: 0 }}
        />
      </div>
      <ul className="m-0 mt-2 flex list-none flex-wrap gap-x-5 gap-y-1 p-0 text-xs" aria-label="Leyenda del mapa">
        {CLASES.map((c) => (
          <li key={c.etiqueta} className="flex items-center gap-2">
            <span aria-hidden="true" className="inline-block size-4 border border-cielo-tinta" style={{ background: c.relleno, opacity: 0.85 }} />
            {c.etiqueta}
          </li>
        ))}
        <li className="flex items-center gap-2">
          <span aria-hidden="true" className="inline-block size-4 border border-dashed border-cielo-tinta bg-cielo-fondo" />
          menos de 5
        </li>
        <li className="flex items-center gap-2">
          <span aria-hidden="true" className="inline-block size-4 border border-dotted border-cielo-tinta bg-panel" />
          {DATO_PROTEGIDO.toLowerCase()}
        </li>
        <li className="flex items-center gap-2">
          <span aria-hidden="true" className="inline-block size-4 border border-dashed border-control" />
          sin dato
        </li>
        {limite && (
          <li className="flex items-center gap-2">
            <span aria-hidden="true" className="inline-block w-5 border-t-2 border-dashed border-tinta" />
            límite municipal oficial
          </li>
        )}
      </ul>
    </figure>
  );
}
