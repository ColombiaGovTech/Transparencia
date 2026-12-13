// Dónde buscar primero (contexto territorial con datos públicos, versión hex400-v1). Ordena zonas
// por negocios, vulnerabilidad y golpe del sismo, cada componente en percentil dentro de la ciudad.
// No asigna apoyos y no usa datos de personas ni registros de TRAZA.
import { lazy, Suspense, useEffect, useState } from "react";
import { formatearNumero } from "../comun/formato.js";
import { Aviso, Cargando } from "../comun/ui/estado.jsx";
import { nombreDeCiudad } from "./ciudades.js";
import { AFECTACIONES, resumenDePrioridad, titularDePrioridad } from "./prioridad-datos.js";
import ficha from "../zonas/prioridad/ficha.json";
import { LeyendaDeCapas } from "../zonas/leyenda-capas.jsx";
import { TarjetasDeCiudad } from "../zonas/tarjetas-ciudad.jsx";
import { usarDatosDeCapas } from "../zonas/usar-capas-dane.js";

const MapaPrioridad = lazy(() => import("./mapa-prioridad.jsx"));
const CAPAS = import.meta.glob("../zonas/prioridad/*.geojson", { query: "?url", import: "default", eager: true });

export function usarPrioridad(ciudad) {
  const [geojson, setGeojson] = useState(null);
  useEffect(() => {
    setGeojson(null);
    const url = ciudad && CAPAS[`../zonas/prioridad/${nombreDeCiudad(ciudad)}.geojson`];
    if (!url) return undefined;
    let vigente = true;
    fetch(url)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((g) => vigente && setGeojson(g))
      .catch(() => vigente && setGeojson(null));
    return () => {
      vigente = false;
    };
  }, [ciudad]);
  return geojson;
}

function BarrasPorPrioridad({ filas, ciudad }) {
  const maximo = Math.max(1, ...filas.map((f) => f.total));
  return (
    <figure className="m-0 min-w-0">
      <figcaption className="mb-2 text-sm font-semibold">Zonas por prioridad y daño observado, {ciudad}</figcaption>
      <ul className="m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0 text-xs" aria-label="Leyenda del daño observado">
        {AFECTACIONES.map((a) => (
          <li key={a.clave} className="flex items-center gap-2">
            <span aria-hidden="true" className="inline-block size-3 border border-tinta" style={{ background: a.relleno }} />
            {a.titulo}
          </li>
        ))}
      </ul>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">Zonas por prioridad y por daño observado en {ciudad}</caption>
          <thead>
            <tr className="border-b border-tinta text-xs uppercase tracking-wider">
              <th scope="col" className="px-2 py-2 text-left font-semibold">Prioridad</th>
              <th scope="col" className="w-1/2 px-2 py-2 text-left font-semibold"><span className="sr-only">Barra</span></th>
              {AFECTACIONES.map((a) => (
                <th key={a.clave} scope="col" className="px-2 py-2 text-right font-semibold">{a.clave}</th>
              ))}
              <th scope="col" className="px-2 py-2 text-right font-semibold">Zonas</th>
            </tr>
          </thead>
          <tbody>
            {filas.map((f) => (
              <tr key={f.valor} className="border-b border-regla">
                <th scope="row" className="whitespace-nowrap px-2 py-2 text-left font-semibold">{f.titulo}</th>
                <td className="px-2 py-2" aria-hidden="true">
                  <span className="flex h-4" style={{ width: `${(f.total / maximo) * 100}%` }}>
                    {AFECTACIONES.map((a) =>
                      f.porAfectacion[a.clave] > 0 ? (
                        <span key={a.clave} className="block h-full border-y border-r border-tinta first:border-l" style={{ background: a.relleno, flexGrow: f.porAfectacion[a.clave] }} />
                      ) : null,
                    )}
                  </span>
                </td>
                {AFECTACIONES.map((a) => (
                  <td key={a.clave} className="cifras px-2 py-2 text-right">{formatearNumero(f.porAfectacion[a.clave])}</td>
                ))}
                <td className="cifras px-2 py-2 text-right font-semibold">{formatearNumero(f.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}

export function Prioridad({ ciudad, limite, geojson }) {
  const filas = resumenDePrioridad(geojson);
  const fuentes = ficha.fuentes_por_ciudad[ciudad];
  const [capaActiva, setCapaActiva] = useState("prioridad");
  const { datos, error: errorDeCapas } = usarDatosDeCapas(ciudad);
  return (
    <section aria-labelledby="titulo-prioridad" className="mt-10 border-t border-tinta pt-6">
      <p className="m-0 mb-2 text-xs font-semibold uppercase tracking-[0.15em] text-secundario">Dónde buscar primero · datos públicos</p>
      <h2 id="titulo-prioridad" className="mt-0">{geojson ? titularDePrioridad(geojson, ciudad) : `Prioridad territorial en ${ciudad}`}</h2>
      <p className="max-w-4xl text-sm text-secundario">
        Hexágonos de 400 m de radio, una malla distinta de las zonas de cifras de 500 m de lado. Ordenan dónde buscar primero a los negocios afectados; no asignan apoyos ni usan datos de personas. Una zona ausente es una zona sin unidades económicas en el visor del CNUE 2021, lo que no prueba que esté libre de afectación. Los puntajes se comparan dentro de cada ciudad, no entre ciudades.
      </p>
      {!geojson ? (
        <Cargando mensaje="Cargando la prioridad territorial…" />
      ) : (
        <div className="mt-4 grid grid-cols-1 gap-6 lg:grid-cols-[3fr_2fr]">
          <div className="min-w-0">
            <Suspense fallback={<Cargando mensaje="Cargando el mapa…" />}>
              <MapaPrioridad geojson={geojson} limite={limite} ciudad={ciudad} datos={datos} capaInicial={capaActiva} alCambiarCapa={setCapaActiva} />
            </Suspense>
            <LeyendaDeCapas capa={capaActiva} geojson={geojson} datos={datos} ciudad={ciudad} />
            {errorDeCapas && (
              <Aviso titulo="No se pudieron cargar los valores de pobreza y daño del sismo.">
                La prioridad y los negocios siguen disponibles; esas dos capas se muestran sin dato.
              </Aviso>
            )}
          </div>
          <div className="grid min-w-0 content-start gap-8">
            <TarjetasDeCiudad ciudad={ciudad} />
            <BarrasPorPrioridad filas={filas} ciudad={ciudad} />
          </div>
        </div>
      )}

      <h3 className="mt-8">Cómo se priorizan las zonas</h3>
      <div className="overflow-x-auto">
        <table className="w-full max-w-4xl border-collapse text-sm">
          <thead>
            <tr className="border-b border-tinta text-xs uppercase tracking-wider">
              <th scope="col" className="px-2 py-2 text-left font-semibold">Componente</th>
              <th scope="col" className="px-2 py-2 text-right font-semibold">Peso</th>
              <th scope="col" className="px-2 py-2 text-left font-semibold">Cómo se calcula</th>
            </tr>
          </thead>
          <tbody>
            <tr className="border-b border-regla align-top">
              <th scope="row" className="px-2 py-2 text-left font-semibold">Negocios</th>
              <td className="cifras px-2 py-2 text-right">40 %</td>
              <td className="px-2 py-2">Unidades económicas del visor del Censo Económico Nacional Urbano (CNUE) 2021 del DANE, sumadas por zona. Son anteriores al sismo y el visor no coincide con el total del anexo oficial: sirven para ordenar zonas dentro de la ciudad, no como total de negocios.</td>
            </tr>
            <tr className="border-b border-regla align-top">
              <th scope="row" className="px-2 py-2 text-left font-semibold">Vulnerabilidad</th>
              <td className="cifras px-2 py-2 text-right">30 %</td>
              <td className="px-2 py-2">Categoría de pobreza multidimensional por manzana del DANE, ponderada por las personas del censo de 2018.</td>
            </tr>
            <tr className="border-b border-regla align-top">
              <th scope="row" className="px-2 py-2 text-left font-semibold">Golpe del sismo</th>
              <td className="cifras px-2 py-2 text-right">30 %</td>
              <td className="px-2 py-2">Edificaciones con daño observado (70 %) e intensidad del ShakeMap del USGS, evento us6000tjl2 (30 %). Por manzana se toma el mayor conteo entre fuentes, para no contar dos veces el mismo edificio.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="mt-3 max-w-4xl text-sm">
        Cada componente se expresa como el percentil de la zona dentro de su ciudad. La prioridad 1 es el 20 % de zonas con mayor puntaje; la 2, el siguiente 30 %; la 3, el resto. Cada manzana entra al hexágono que contiene su centro. El satélite no ve el interior de los edificios y la cobertura del daño cambia entre ciudades.
      </p>
      <p className="mt-2 text-xs text-secundario">
        Fuente: {fuentes ?? "sin dato"}. Versión {ficha.metodo_version}, corte {ficha.corte}. Mapa: © colaboradores de OpenStreetMap.
      </p>
    </section>
  );
}
