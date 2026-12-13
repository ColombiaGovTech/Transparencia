// Gráfica de barras de las entregas por estado en una ciudad (issue #20, ADR 0009: Chartist).
// Solo cifras publicadas por la API: una cifra protegida no se dibuja como cero, se omite y la
// tabla equivalente la rotula (CA-17). Barras desde cero, rótulos en tinta.
import { BarChart } from "chartist";
import { useEffect, useRef } from "react";
import { esNumero, METRICAS_DE_ENTREGA, textoDeCifra } from "./cifras-datos.js";

const CORTOS = { entregas_programadas: "Programadas", entregas_reportadas: "Reportadas", entregas_confirmadas: "Confirmadas" };

export default function Grafica({ total, ciudad }) {
  const nodo = useRef(null);
  useEffect(() => {
    if (!nodo.current || !total) return undefined;
    const etiquetas = METRICAS_DE_ENTREGA.map((m) => CORTOS[m.clave]);
    const valores = METRICAS_DE_ENTREGA.map((m) => (esNumero(total[m.clave]) ? total[m.clave] : null));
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
      <div ref={nodo} className="grafica-traza" aria-hidden="true" />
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
