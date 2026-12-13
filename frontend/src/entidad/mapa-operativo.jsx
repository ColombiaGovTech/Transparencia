// Mapa operativo de la entidad (issue #21, Parte 1): las entregas de la organización en el punto
// de su negocio, con su estado escrito, filtros por jornada y por grupo, y el resumen por
// jornada. Se actualiza solo, sin recargar la página, con un sondeo cada 15 segundos (CA-7); el
// flujo de eventos del servidor llega en la Parte 2. Todo sale de las rutas de lectura de la
// API, bajo los permisos por fila: la entidad ve solo lo suyo (CA-1).
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { API_BASE_URL } from "../comun/entorno.js";
import { formatearFechaHora, formatearNumero } from "../comun/formato.js";
import { sesionEsReal } from "../comun/sesion.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Campo, Seleccion } from "../comun/ui/campo.jsx";
import { cn } from "../comun/ui/cn.js";
import { Aviso, Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { Encabezado } from "./encabezado.jsx";
import { ciudadDeLasEntregas, filtrar, GRUPOS, INTERVALO_SONDEO_MS, resumenPorJornada, SIN_ENTREGAS, SIN_UBICACION, unir } from "./operativo-datos.js";
import { CIUDADES_DANE } from "../zonas/capas-dane.js";
import { TarjetasDeCiudad } from "../zonas/tarjetas-ciudad.jsx";
import { usarZonasDeCiudad } from "../zonas/usar-capas-dane.js";
import { Boton } from "../comun/ui/boton.jsx";
import { EtiquetaEstado } from "../comun/ui/etiqueta-estado.jsx";

const Mapa = lazy(() => import("./mapa-operativo-leaflet.jsx"));
const RUTAS = {
  entregas: "/api/entregas/entregas?incluir_anuladas=true",
  negocios: "/api/registro/negocios",
  jornadas: "/api/entregas/jornadas",
  posiciones: "/api/entregas/posiciones",
};

function usarEventosEnVivo(recargas) {
  useEffect(() => {
    if (typeof EventSource === "undefined" || !sesionEsReal()) return undefined;
    const fuente = new EventSource(`${API_BASE_URL}/api/entregas/eventos`, { withCredentials: true });
    const alActualizar = () => {
      if (document.visibilityState === "visible") recargas.forEach((r) => r());
    };
    fuente.addEventListener("actualizado", alActualizar);
    return () => {
      fuente.removeEventListener("actualizado", alActualizar);
      fuente.close();
    };
  }, recargas); // eslint-disable-line react-hooks/exhaustive-deps
}

function usarSondeo(recargas) {
  useEffect(() => {
    const reloj = setInterval(() => {
      if (document.visibilityState === "visible") recargas.forEach((r) => r());
    }, INTERVALO_SONDEO_MS);
    return () => clearInterval(reloj);
  }, recargas); // eslint-disable-line react-hooks/exhaustive-deps
}

export default function MapaOperativoPagina() {
  const entregas = usarConsulta(RUTAS.entregas);
  const negocios = usarConsulta(RUTAS.negocios);
  const jornadas = usarConsulta(RUTAS.jornadas);
  const posiciones = usarConsulta(RUTAS.posiciones);
  usarSondeo([entregas.recargar, negocios.recargar, jornadas.recargar, posiciones.recargar]);
  usarEventosEnVivo([entregas.recargar, posiciones.recargar]);

  const [jornadaId, setJornadaId] = useState("");
  const [grupo, setGrupo] = useState("");
  const [ciudadElegida, setCiudadElegida] = useState("");
  const [seleccion, setSeleccion] = useState(null);
  const alSeleccionar = useCallback((id) => setSeleccion(id), []);

  const listos = entregas.datos && negocios.datos && jornadas.datos;
  const items = useMemo(
    () => (listos ? unir({ entregas: entregas.datos.datos, negocios: negocios.datos.datos, jornadas: jornadas.datos.datos }) : []),
    [listos, entregas.datos, negocios.datos, jornadas.datos],
  );
  const visibles = filtrar(items, { jornadaId, grupo });
  const ciudadCapas = ciudadElegida || ciudadDeLasEntregas(items) || CIUDADES_DANE[0];
  const zonas = usarZonasDeCiudad(ciudadCapas);
  const resumen = resumenPorJornada(items);
  const error = entregas.error ?? negocios.error ?? jornadas.error;
  const conJornadas = (jornadas.datos?.datos ?? []).filter((j) => !j.anulado_en);
  const actualizado = entregas.consultadoEn;

  return (
    <section aria-labelledby="titulo-pagina">
      <Encabezado titulo="Mapa operativo">Estado de las entregas de las jornadas activas, en el punto de cada negocio.</Encabezado>
      {!listos && !error && <Cargando mensaje="Cargando las entregas…" />}
      {error && !listos && <ErrorDeCarga error={error} alReintentar={() => { entregas.recargar(); negocios.recargar(); jornadas.recargar(); }} />}
      {error && listos && <Aviso titulo="No se pudo actualizar. Se muestra la última consulta." tono="alarma" rol="alert" />}

      {listos && items.length === 0 && <Vacio>{SIN_ENTREGAS}</Vacio>}
      {listos && items.length > 0 && (
        <>
          <p className="text-sm text-secundario" aria-live="polite">
            Actualización en vivo por eventos del servidor (respaldo cada 15 segundos). Entregadores con ubicación activa:{" "}
            {formatearNumero((posiciones.datos?.datos ?? []).length)}. Última consulta: {formatearFechaHora(actualizado)} (hora de Bogotá).
          </p>
          <div className="my-4 grid gap-4 sm:grid-cols-2 lg:max-w-5xl lg:grid-cols-3">
            <Campo etiqueta="Jornada">
              {(p) => (
                <Seleccion {...p} value={jornadaId} onChange={(e) => setJornadaId(e.target.value)}>
                  <option value="">Todas las jornadas</option>
                  {conJornadas.map((j) => <option key={j.id} value={j.id}>{j.nombre ?? "Jornada"} · {j.zona_codigo ?? "sin zona"}</option>)}
                </Seleccion>
              )}
            </Campo>
            <Campo etiqueta="Grupo de entregas">
              {(p) => (
                <Seleccion {...p} value={grupo} onChange={(e) => setGrupo(e.target.value)}>
                  <option value="">Todos los grupos</option>
                  {GRUPOS.map((g) => <option key={g.clave} value={g.clave}>{g.titulo}</option>)}
                </Seleccion>
              )}
            </Campo>
            <Campo etiqueta="Ciudad de las capas de zonas">
              {(p) => (
                <Seleccion {...p} value={ciudadCapas} onChange={(e) => setCiudadElegida(e.target.value)}>
                  {CIUDADES_DANE.map((c) => <option key={c} value={c}>{c}</option>)}
                </Seleccion>
              )}
            </Campo>
          </div>

          <h2 className="mt-2">Resumen por jornada</h2>
          <div className="overflow-x-auto" role="region" aria-label="Resumen por jornada" tabIndex={0}>
            <table className="w-full border-collapse text-sm">
              <caption className="sr-only">Entregas de cada jornada por grupo</caption>
              <thead>
                <tr className="border-b border-tinta text-xs uppercase tracking-wider">
                  <th scope="col" className="px-2 py-3 text-left font-semibold">Jornada</th>
                  <th scope="col" className="px-2 py-3 text-left font-semibold">Zona</th>
                  {GRUPOS.map((g) => <th key={g.clave} scope="col" className="px-2 py-3 text-right font-semibold">{g.titulo}</th>)}
                </tr>
              </thead>
              <tbody>
                {resumen.map((r) => (
                  <tr key={r.jornadaId} className={cn("border-b border-regla", r.jornadaId === jornadaId && "bg-cielo-fondo font-semibold")}>
                    <th scope="row" className="px-2 py-2 text-left font-normal">{r.jornada}</th>
                    <td className="px-2 py-2">{r.zona ?? "sin dato"}</td>
                    {GRUPOS.map((g) => <td key={g.clave} className="cifras px-2 py-2 text-right">{formatearNumero(r[g.clave])}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="mt-6">
            <Suspense fallback={<Cargando mensaje="Cargando el mapa…" />}>
              <Mapa items={visibles} seleccion={seleccion} alSeleccionar={alSeleccionar} zonas={zonas} />
            </Suspense>
            {zonas.error && <Aviso titulo="No se pudieron cargar las capas de zonas.">Las entregas siguen en el mapa.</Aviso>}
          </div>
          <div className="mt-6">
            <TarjetasDeCiudad ciudad={ciudadCapas} nivel="h2" enFila />
          </div>

          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <h2>Entregas ({formatearNumero(visibles.length)} de {formatearNumero(items.length)})</h2>
            {(jornadaId || grupo) && (
              <Boton variante="texto" onClick={() => { setJornadaId(""); setGrupo(""); }}>
                Limpiar filtros
              </Boton>
            )}
          </div>
          <ul className="m-0 list-none border-t border-tinta p-0 md:hidden">
            {visibles.map((x) => (
              <li key={x.id} className={cn("border-b border-regla py-3", seleccion === x.id && "bg-cielo-fondo px-2")}>
                <EtiquetaEstado estado={x.etiqueta === "Cancelada" ? "cancelada" : x.estado} texto={x.etiqueta} />
                <p className="m-0 mt-1 font-semibold">{x.negocio ?? "sin dato"}</p>
                <p className="m-0 text-sm text-secundario">{x.jornada}</p>
                {x.punto ? (
                  <Boton variante="texto" className="-ml-2" aria-label={`Ver en el mapa: ${x.negocio ?? "entrega"}`} aria-pressed={seleccion === x.id} onClick={() => setSeleccion(x.id)}>
                    Ver en el mapa
                  </Boton>
                ) : (
                  <p className="m-0 text-sm text-secundario">{SIN_UBICACION}</p>
                )}
              </li>
            ))}
          </ul>
          <div className="overflow-x-auto max-md:hidden" role="region" aria-label="Lista de entregas" tabIndex={0}>
            <table className="w-full border-collapse text-sm">
              <caption className="sr-only">Entregas del filtro, con su estado</caption>
              <thead>
                <tr className="border-b border-tinta text-xs uppercase tracking-wider">
                  <th scope="col" className="px-2 py-3 text-left font-semibold">Estado</th>
                  <th scope="col" className="px-2 py-3 text-left font-semibold">Negocio</th>
                  <th scope="col" className="px-2 py-3 text-left font-semibold">Jornada</th>
                  <th scope="col" className="px-2 py-3 text-right font-semibold">Ubicación</th>
                </tr>
              </thead>
              <tbody>
                {visibles.map((x) => (
                  <tr key={x.id} aria-current={seleccion === x.id || undefined} className={cn("border-b border-regla", seleccion === x.id && "bg-cielo-fondo font-semibold")}>
                    <td className="px-2 py-2">
                      <EtiquetaEstado estado={x.etiqueta === "Cancelada" ? "cancelada" : x.estado} texto={x.etiqueta} />
                    </td>
                    <td className="px-2 py-2">{x.negocio ?? "sin dato"}</td>
                    <td className="px-2 py-2">{x.jornada}</td>
                    <td className="px-2 py-1 text-right">
                      {x.punto ? (
                        <Boton variante="texto" aria-label={`Ver en el mapa: ${x.negocio ?? "entrega"}`} aria-pressed={seleccion === x.id} onClick={() => setSeleccion(x.id)}>
                          Ver en el mapa
                        </Boton>
                      ) : (
                        <span className="text-secundario">{SIN_UBICACION}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Procedencia>
            Fuente: API de TRAZA, GET {RUTAS.entregas}, {RUTAS.negocios} y {RUTAS.jornadas}. Datos ficticios. Consultado el {formatearFechaHora(actualizado)} (hora de Bogotá). Mapa: © colaboradores de OpenStreetMap.
          </Procedencia>
        </>
      )}
    </section>
  );
}
