// Observatorio público (issue #20): dónde está la necesidad y dónde llegó la ayuda, sin exponer a
// nadie. Pide el corte a la API con GET sin credenciales (CA-1, CA-4) y la geometría por separado,
// desde el propio sitio (CA-15). Programadas, reportadas y confirmadas van siempre por separado
// (CA-2). Debajo del mapa, la tabla con las mismas cifras (CA-16). Si la API no responde se
// conserva el último corte con su fecha (CL-2); si el mapa falla, la tabla sigue (CL-3).
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { formatearFechaHora } from "../comun/formato.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Campo, Seleccion } from "../comun/ui/campo.jsx";
import { cn } from "../comun/ui/cn.js";
import { Aviso, Cargando, ErrorDeCarga, Procedencia } from "../comun/ui/estado.jsx";
import { nombreDeCiudad } from "./ciudades.js";
import {
  ciudadesDe, EXPLICACION_PROTEGIDO, hayCifrasOcultas, INTERVALO_CORTE_MS, METRICAS, motivoSinMapa, SIN_ACTUALIZAR,
  textoDeCifra, tipoDeCifra, titularDe, totalDe, zonasDe,
} from "./cifras-datos.js";
import versionGeometria from "../zonas/version.json";
import { Embudo } from "./embudo.jsx";
import { Comparacion } from "./comparacion.jsx";
import { Preguntas } from "./preguntas.jsx";
import { csvDeLaVista, nombreDeArchivo } from "./exportar.js";
import { Prioridad, usarPrioridad } from "./prioridad.jsx";
import fichaPrioridad from "../zonas/prioridad/ficha.json";
import { Boton } from "../comun/ui/boton.jsx";
import "./impresion.css";
import { Portada } from "./portada.jsx";

const Mapa = lazy(() => import("./mapa.jsx"));
const Grafica = lazy(() => import("./grafica.jsx"));
const GEOMETRIAS = import.meta.glob("../zonas/*.geojson", { query: "?url", import: "default", eager: true });
// Límite municipal oficial de cada ciudad (DANE, MGN 2025), solo como contexto: no lleva cifras.
const LIMITES = import.meta.glob("../zonas/limites/*.geojson", { query: "?url", import: "default", eager: true });
const RUTA = "/api/observatorio/cifras";

function descargarCsv(datos) {
  const blob = new Blob([csvDeLaVista(datos)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = nombreDeArchivo(datos.ciudad, datos.corte);
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function usarLimite(ciudad) {
  const [limite, setLimite] = useState(null);
  useEffect(() => {
    setLimite(null);
    const url = ciudad && LIMITES[`../zonas/limites/${nombreDeCiudad(ciudad)}.geojson`];
    if (!url) return undefined;
    let vigente = true;
    fetch(url)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((g) => vigente && setLimite(g))
      .catch(() => vigente && setLimite(null)); // sin límite el mapa sigue con sus zonas
    return () => {
      vigente = false;
    };
  }, [ciudad]);
  return limite;
}

function usarGeometria(ciudad, versionDelCorte) {
  const [estado, setEstado] = useState({ geojson: null, error: null });
  useEffect(() => {
    if (!ciudad) {
      setEstado({ geojson: null, error: "Todavía no hay zonas publicadas en este corte." });
      return undefined;
    }
    // Cifras y zonas se unen solo con la misma versión de malla; sin versión declarada, no (CL-7).
    const motivo = motivoSinMapa(versionDelCorte, versionGeometria.version);
    if (motivo) {
      setEstado({ geojson: null, error: motivo });
      return undefined;
    }
    const url = GEOMETRIAS[`../zonas/${nombreDeCiudad(ciudad)}.geojson`];
    if (!url) {
      setEstado({ geojson: null, error: "No hay mapa para esta ciudad todavía. Las cifras siguen en la tabla." });
      return undefined;
    }
    let vigente = true;
    fetch(url)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((g) => vigente && setEstado({ geojson: g, error: null }))
      .catch(() => vigente && setEstado({ geojson: null, error: "El mapa no cargó. Las cifras siguen en la tabla." }));
    return () => {
      vigente = false;
    };
  }, [ciudad, versionDelCorte]);
  return estado;
}

function Cifra({ valor }) {
  const tipo = tipoDeCifra(valor);
  return (
    <span className={cn(tipo !== "numero" && "text-secundario")} title={tipo === "protegido" ? EXPLICACION_PROTEGIDO : undefined}>
      {textoDeCifra(valor)}
    </span>
  );
}

function Tira({ total, ciudad }) {
  if (!total) return null;
  return (
    <dl className="m-0 grid border-t-2 border-b border-t-cielo border-b-regla sm:grid-cols-3 lg:grid-cols-6" aria-label={`Totales de ${ciudad}`}>
      {METRICAS.map((m) => (
        <div key={m.clave} className="border-b border-regla px-3 py-3 sm:border-r last:border-r-0">
          <dt className="text-xs text-secundario">{m.titulo}</dt>
          <dd className="cifras m-0 mt-1 text-lg font-semibold"><Cifra valor={total[m.clave]} /></dd>
        </div>
      ))}
    </dl>
  );
}

function TablaDeZonas({ zonas, ciudad, seleccion, alSeleccionar }) {
  return (
    <div className="overflow-x-auto" role="region" aria-label={`Tabla de cifras por zona en ${ciudad}`} tabIndex={0}>
      <table className="w-full border-collapse text-sm">
        <caption className="sr-only">Cifras por zona en {ciudad}, del mismo corte que el mapa</caption>
        <thead className="sticky top-0 bg-panel">
          <tr className="border-b border-tinta text-xs uppercase tracking-wider">
            <th scope="col" className="px-2 py-3 text-left font-semibold">Zona</th>
            {METRICAS.map((m) => (
              <th key={m.clave} scope="col" className="px-2 py-3 text-right font-semibold">{m.titulo}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {zonas.map((z) => (
            <tr key={z.zona_codigo} aria-current={seleccion === z.zona_codigo || undefined} className={cn("border-b border-regla", seleccion === z.zona_codigo && "bg-cielo-fondo font-semibold")}>
              <th scope="row" className="whitespace-nowrap px-2 py-1 text-left font-normal">
                <button type="button" className="min-h-11 cursor-pointer underline underline-offset-4" onClick={() => alSeleccionar(z.zona_codigo)}>
                  {z.zona_codigo}
                </button>
              </th>
              {METRICAS.map((m) => (
                <td key={m.clave} className="cifras px-2 py-1 text-right"><Cifra valor={z[m.clave]} /></td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// Vuelve a pedir el corte cuando vence su intervalo (ADR 0010 §2), solo con la pestaña visible, y
// al volver a ella. Si falla, la página conserva el corte anterior y lo dice (CL-2).
function usarRenovacion(recargar) {
  useEffect(() => {
    const visible = () => document.visibilityState === "visible";
    const id = setInterval(() => visible() && recargar(), INTERVALO_CORTE_MS);
    const alVolver = () => visible() && recargar();
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", alVolver);
    };
  }, [recargar]);
}

export default function Cifras() {
  const { estado, datos, error, consultadoEn, recargar } = usarConsulta(RUTA, { publico: true });
  usarRenovacion(recargar);
  const [corte, setCorte] = useState(null); // el último corte válido que la página ya tiene (CL-2)
  useEffect(() => {
    if (datos) setCorte(datos);
  }, [datos]);

  const ciudades = useMemo(() => ciudadesDe(corte), [corte]);
  const [ciudad, setCiudad] = useState("");
  const [metricaClave, setMetricaClave] = useState("entregas_confirmadas");
  const [seleccion, setSeleccion] = useState(null);
  const ciudadActiva = ciudad || ciudades[0] || "";
  const metrica = METRICAS.find((m) => m.clave === metricaClave) ?? METRICAS[0];
  const zonas = useMemo(() => zonasDe(corte, ciudadActiva), [corte, ciudadActiva]);
  const total = totalDe(corte, ciudadActiva);
  const geometria = usarGeometria(ciudadActiva, corte?.geometria);
  const limite = usarLimite(ciudadActiva);
  const fuenteLimite = limite?.features?.[0]?.properties;
  const prioridad = usarPrioridad(ciudadActiva);

  return (
    <section aria-labelledby="titulo-pagina">
      <Portada />
      <p className="m-0 mb-2 text-xs font-semibold uppercase tracking-[0.15em] text-secundario">Observatorio público</p>
      <h2 className="mt-0">{corte ? titularDe(corte, ciudadActiva) : "Cifras por zona"}</h2>
      {estado === "cargando" && !corte && <Cargando mensaje="Cargando el corte de cifras…" />}
      {estado === "error" && !corte && <ErrorDeCarga error={error} alReintentar={recargar} />}
      {estado === "error" && corte && <Aviso titulo={SIN_ACTUALIZAR} tono="alarma" rol="alert" />}

      {corte && (
        <>
          <p className="text-sm text-secundario">
            Corte del {formatearFechaHora(corte.generado_en)} (hora de Bogotá). Cada cifra cuenta al menos {corte.k} personas distintas; las de 1 a 4 se publican como "menos de {corte.k}".
          </p>
          <div className="my-4 grid gap-4 sm:grid-cols-2 lg:max-w-3xl">
            <Campo etiqueta="Ciudad">
              {(p) => (
                <Seleccion {...p} value={ciudadActiva} onChange={(e) => { setCiudad(e.target.value); setSeleccion(null); }}>
                  {ciudades.map((c) => <option key={c} value={c}>{c}</option>)}
                </Seleccion>
              )}
            </Campo>
            <Campo etiqueta="Cifra del mapa">
              {(p) => (
                <Seleccion {...p} value={metrica.clave} onChange={(e) => setMetricaClave(e.target.value)}>
                  {METRICAS.map((m) => <option key={m.clave} value={m.clave}>{m.titulo}</option>)}
                </Seleccion>
              )}
            </Campo>
          </div>

          <div className="no-imprimir mb-4 flex flex-wrap items-center gap-3">
            <Boton variante="secundario" onClick={() => descargarCsv({ corte, ciudad: ciudadActiva, total, zonas, prioridad, fichaPrioridad })}>
              Descargar CSV de {ciudadActiva}
            </Boton>
            <Boton variante="secundario" onClick={() => window.print()}>
              Imprimir o guardar PDF
            </Boton>
            <span className="text-xs text-secundario">Mismo corte, ciudad y supresión que esta pantalla.</span>
          </div>

          <Tira total={total} ciudad={ciudadActiva} />

          <Preguntas total={total} ciudad={ciudadActiva} />

          <Embudo total={total} ciudad={ciudadActiva} k={corte.k} />

          <Comparacion ciudades={corte.ciudades} actual={ciudadActiva} />

          <div className="mt-6" id="mapa-zonas">
            {geometria.error ? (
              <Aviso titulo={geometria.error} />
            ) : geometria.geojson ? (
              <Suspense fallback={<Cargando mensaje="Cargando el mapa…" />}>
                <Mapa geojson={geometria.geojson} limite={limite} zonas={zonas} metrica={metrica} ciudad={ciudadActiva} seleccion={seleccion} alSeleccionar={setSeleccion} />
              </Suspense>
            ) : (
              <Cargando mensaje="Cargando el mapa…" />
            )}
          </div>

          <h2>{ciudadActiva ? `Cifras por zona en ${ciudadActiva}` : "Cifras por zona"}</h2>
          <TablaDeZonas zonas={zonas} ciudad={ciudadActiva} seleccion={seleccion} alSeleccionar={setSeleccion} />
          {hayCifrasOcultas([...zonas, total]) && (
            <p className="mt-2 text-sm text-secundario">
              "Menos de {corte.k}" cubre de 1 a {corte.k - 1} personas. "Dato protegido": {EXPLICACION_PROTEGIDO.charAt(0).toLowerCase() + EXPLICACION_PROTEGIDO.slice(1)}
            </p>
          )}

          <h2>Entregas por estado</h2>
          <Suspense fallback={<Cargando mensaje="Cargando la gráfica…" />}>
            <Grafica total={total} ciudad={ciudadActiva} />
          </Suspense>

          <Procedencia>
            Fuente: TRAZA, GET {RUTA} · datos ficticios · corte {formatearFechaHora(corte.generado_en)} Bogotá · {ciudadActiva} · geometría {corte.geometria ?? "sin dato"} · consultado {formatearFechaHora(consultadoEn)}. Mapa: © colaboradores de OpenStreetMap.
            {fuenteLimite && ` Límite municipal de ${fuenteLimite.municipio} (DIVIPOLA ${fuenteLimite.divipola}): ${fuenteLimite.fuente}, consultado el ${fuenteLimite.consultado}, simplificado (${fuenteLimite.simplificacion}).`}
          </Procedencia>

          <Prioridad ciudad={ciudadActiva} limite={limite} geojson={prioridad} />
        </>
      )}
    </section>
  );
}
