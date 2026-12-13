// Gráfica de barras de las entregas por estado en una ciudad (issue #20, ADR 0009: Chartist).
// Solo cifras publicadas por la API: una cifra protegida no se dibuja como cero ni como hueco mudo;
// su rótulo en el eje dice por qué falta, y la tabla equivalente la nombra (CA-5, CA-17). Si
// ninguna cifra es un número, no se dibuja un marco vacío: se dice. Barras desde cero.
import { BarChart } from "chartist";
import { useEffect, useRef } from "react";
import { METRICAS_DE_ENTREGA, serieDeEntregas, textoDeCifra, tipoDeCifra } from "./cifras-datos.js";

const CORTOS = { entregas_programadas: "Programadas", entregas_reportadas: "Reportadas", entregas_confirmadas: "Confirmadas" };

export default function Grafica({ total, ciudad }) {
  const nodo = useRef(null);
  const serie = serieDeEntregas(total, CORTOS);
  useEffect(() => {
    if (!nodo.current || !total) return undefined;
    const { etiquetas, valores, hayNumeros } = serieDeEntregas(total, CORTOS);
    if (!hayNumeros) return undefined;
    const grafica = new BarChart(nodo.current, { labels: etiquetas, series: [valores] }, {
      low: 0,
      axisY: { onlyInteger: true },
      height: "14rem",
      chartPadding: { top: 12, right: 8, bottom: 4, left: 8 },
    });
    return () => grafica.detach();
  }, [total]);

  if (!total) return null;
  return (
    <figure className="m-0">
      <figcaption className="mb-2 text-sm font-semibold">Entregas por estado en {ciudad}, contadas por separado</figcaption>
      {serie.hayNumeros ? (
        <>
          <div ref={nodo} className="grafica-traza" aria-hidden="true" />
          {METRICAS_DE_ENTREGA.filter((m) => tipoDeCifra(total[m.clave]) !== "numero").map((m) => (
            <p key={m.clave} className="m-0 mt-1 flex items-center gap-2 text-xs text-secundario">
              <span aria-hidden="true" className="inline-block h-3 w-5 border border-dashed border-cielo-tinta bg-cielo-fondo" />
              {CORTOS[m.clave]}: {textoDeCifra(total[m.clave])}. Sin barra porque es una cifra protegida, no un cero.
            </p>
          ))}
        </>
      ) : (
        <p className="m-0 text-sm text-secundario">En este corte ninguna cifra de entregas de {ciudad} se puede publicar como número; la tabla dice por qué.</p>
      )}
      <table className="mt-3 w-full border-collapse text-sm">
        <caption className="sr-only">Entregas por estado en {ciudad}</caption>
        <thead>
          <tr className="border-b border-tinta text-xs uppercase tracking-wider">
            {METRICAS_DE_ENTREGA.map((m) => (
              <th key={m.clave} scope="col" className="px-2 py-2 text-right font-semibold">{CORTOS[m.clave]}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr className="border-b border-regla">
            {METRICAS_DE_ENTREGA.map((m) => (
              <td key={m.clave} className="cifras px-2 py-2 text-right">{textoDeCifra(total[m.clave])}</td>
            ))}
          </tr>
        </tbody>
      </table>
    </figure>
  );
}
