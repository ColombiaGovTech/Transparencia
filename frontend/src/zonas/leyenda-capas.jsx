// Leyenda de las capas de zonas, debajo del mapa: la línea fija del método, la capa encendida con
// sus clases (cuántas zonas hay en cada una, no cuántos negocios), su fuente y su corte. La leyenda
// es también la lectura sin mapa: las zonas no son paradas de Tab.
import { useMemo } from "react";
import { formatearFecha, formatearNumero } from "../comun/formato.js";
import { capaDe, fuenteDeCapa, LINEA_FIJA, resumenDeCapa } from "./capas-dane.js";
import ficha from "./prioridad/ficha.json";

export function LeyendaDeCapas({ capa, geojson, datos, ciudad }) {
  const info = capaDe(capa);
  const resumen = useMemo(() => (info && geojson ? resumenDeCapa(capa, geojson, datos) : null), [capa, geojson, datos, info]);
  const fuente = (capa === "prioridad" ? (ficha.fuentes_por_ciudad[ciudad] ?? "sin dato") : fuenteDeCapa(capa, ciudad))?.replace(/\.$/, "");
  const corte = formatearFecha(datos?.corte ?? ficha.corte);
  return (
    <div className="mt-2 text-xs" aria-label="Capas del mapa" role="group">
      <p className="m-0 border-t border-regla pt-2" data-linea-fija>{LINEA_FIJA}</p>
      {!info && (
        <p className="m-0 mt-2 text-secundario">Ninguna capa de zonas está encendida. Enciéndala desde el selector de capas del mapa (el botón de la esquina superior derecha).</p>
      )}
      {info && (
        <div aria-live="polite">
          <p className="m-0 mt-2 font-semibold">{info.titulo}, {ciudad}: {info.unidad}</p>
          {resumen && (
            <ul className="m-0 mt-1 flex list-none flex-wrap gap-x-5 gap-y-1 p-0" aria-label={`Leyenda de ${info.titulo.toLowerCase()}`}>
              {resumen.clases.map((c) => (
                <li key={c.etiqueta} className="flex items-center gap-2">
                  <span aria-hidden="true" className="inline-block size-4 border border-control" style={{ background: c.relleno, opacity: Math.min(1, c.opacidad + 0.15) }} />
                  <span>{c.etiqueta}</span>
                  <span className="cifras text-secundario">{formatearNumero(c.total)} {c.total === 1 ? "zona" : "zonas"}</span>
                </li>
              ))}
              {resumen.sinDato > 0 && (
                <li className="flex items-center gap-2">
                  <span aria-hidden="true" className="inline-block size-4 border border-dashed border-control bg-panel" />
                  <span>{info.sinDato.etiqueta}</span>
                  <span className="cifras text-secundario">{formatearNumero(resumen.sinDato)} {resumen.sinDato === 1 ? "zona" : "zonas"}</span>
                </li>
              )}
            </ul>
          )}
          {info.aviso && <p className="m-0 mt-1 text-secundario">{info.aviso}</p>}
          <p className="m-0 mt-1 text-secundario">
            Fuente: {fuente}. Zonas del método {ficha.metodo_version}, corte {corte}.
          </p>
        </div>
      )}
    </div>
  );
}
