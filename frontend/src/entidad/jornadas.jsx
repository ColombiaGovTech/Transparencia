// Gestión de programas, jornadas, candidatos ordenados por puntaje y asignación de entregadores (#18).
import { useCallback, useEffect, useRef, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { sesionActual } from "../comun/sesion.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { cn } from "../comun/ui/cn.js";
import { Aviso, Cargando, Vacio } from "../comun/ui/estado.jsx";
import { EtiquetaEstado } from "../comun/ui/etiqueta-estado.jsx";
import { claveDeEstado } from "../comun/estados-entrega.js";
import { abreviarCodigo, formatearFecha, formatearProporcion, SIN_DATO } from "../comun/formato.js";
import { TEXTOS } from "./roles.js";
import { Encabezado } from "./encabezado.jsx";

export default function Jornadas() {
  const rol = sesionActual()?.rol;
  const puedeOperar = rol === "entidad" || rol === "admin";

  const [programas, setProgramas] = useState([]);
  const [jornadas, setJornadas] = useState([]);
  const [zonas, setZonas] = useState([]);
  const [entregadores, setEntregadores] = useState([]);
  const [todasEntregas, setTodasEntregas] = useState(null);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [enviando, setEnviando] = useState(false);

  // Formularios de creación
  const [progNombre, setProgNombre] = useState("");
  const [progTipo, setProgTipo] = useState("kit de alimentos");
  const [progInicio, setProgInicio] = useState("2026-12-01");
  const [progFin, setProgFin] = useState("2026-12-31");

  const [jorNombre, setJorNombre] = useState("");
  const [jorPrograma, setJorPrograma] = useState("");
  const [jorZona, setJorZona] = useState("");
  const [jorFecha, setJorFecha] = useState("2026-12-20");

  // Detalle de jornada seleccionada
  const [seleccionada, setSeleccionada] = useState(null);
  const [candidatos, setCandidatos] = useState([]);
  const [entregasJornada, setEntregasJornada] = useState([]);
  const [entregadorElegido, setEntregadorElegido] = useState("");
  const [motivoCancel, setMotivoCancel] = useState("");
  const detalle = useRef(null);

  // Al abrir el detalle, el foco y la vista van a él: queda debajo de una lista que puede ser larga.
  useEffect(() => {
    if (seleccionada) detalle.current?.focus();
  }, [seleccionada?.id]);

  const cargarBase = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const [p, j, z, ent, todas] = await Promise.all([
        obtener("/api/entregas/programas"),
        obtener("/api/entregas/jornadas"),
        obtener("/api/observatorio/zonas").catch(() => ({ datos: [] })),
        obtener("/api/identidad/entregadores").catch(() => ({ datos: [] })),
        obtener("/api/entregas/entregas").catch(() => null),
      ]);
      setTodasEntregas(todas?.datos ?? null);
      const lp = p?.datos ?? [];
      const lz = z?.datos ?? [];
      const le = ent?.datos ?? [];
      setProgramas(lp);
      setJornadas(j?.datos ?? []);
      setZonas(lz);
      setEntregadores(le);
      if (!jorPrograma && lp[0]) setJorPrograma(lp[0].id);
      if (!jorZona && lz[0]) setJorZona(lz[0].codigo);
      if (!entregadorElegido && le[0]) setEntregadorElegido(le[0].id);
    } catch (e) {
      setError(e.message || "No se pudieron cargar las jornadas.");
    } finally {
      setCargando(false);
    }
  }, [entregadorElegido, jorPrograma, jorZona]);

  useEffect(() => {
    cargarBase();
  }, [cargarBase]);

  const cargarDetalle = useCallback(async (jornada) => {
    setSeleccionada(jornada);
    setError(null);
    try {
      const [cand, ent] = await Promise.all([
        obtener(`/api/entregas/jornadas/${jornada.id}/candidatos`),
        obtener(`/api/entregas/jornadas/${jornada.id}/entregas`),
      ]);
      setCandidatos(cand?.datos ?? []);
      setEntregasJornada(ent?.datos ?? []);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  async function crearPrograma(e) {
    e.preventDefault();
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      await enviar("/api/entregas/programas", {
        cuerpo: { nombre: progNombre, tipo_apoyo: progTipo, periodo_inicio: progInicio, periodo_fin: progFin },
      });
      setProgNombre("");
      setAviso("Programa creado.");
      await cargarBase();
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function crearJornada(e) {
    e.preventDefault();
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      const creada = await enviar("/api/entregas/jornadas", {
        cuerpo: { programa_id: jorPrograma, zona_codigo: jorZona, nombre: jorNombre, fecha: jorFecha },
      });
      setJorNombre("");
      setAviso("Jornada creada.");
      await cargarBase();
      if (creada?.id) await cargarDetalle(creada);
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function incluirBeneficiario(beneficiarioId) {
    if (!seleccionada) return;
    setEnviando(true);
    setError(null);
    try {
      await enviar(`/api/entregas/jornadas/${seleccionada.id}/entregas`, {
        cuerpo: { beneficiario_ids: [beneficiarioId] },
      });
      setAviso("Beneficiario incluido en la jornada.");
      await cargarDetalle(seleccionada);
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function asignarEntregador(entregaId) {
    if (!entregadorElegido || !seleccionada) return;
    setEnviando(true);
    setError(null);
    try {
      await enviar(`/api/entregas/entregas/${entregaId}/entregador`, {
        cuerpo: { entregador_id: entregadorElegido },
      });
      setAviso("Entregador asignado.");
      await cargarDetalle(seleccionada);
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function cancelarJornada(e) {
    e.preventDefault();
    if (!seleccionada || !motivoCancel.trim()) return;
    setEnviando(true);
    setError(null);
    try {
      await enviar(`/api/entregas/jornadas/${seleccionada.id}/cancelacion`, {
        cuerpo: { motivo: motivoCancel.trim() },
      });
      setMotivoCancel("");
      setSeleccionada(null);
      setAviso("Jornada cancelada con motivo.");
      await cargarBase();
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  const ordenadas = [...jornadas].sort((a, b) => String(a.fecha).localeCompare(String(b.fecha)) || String(a.nombre).localeCompare(String(b.nombre)));
  // Avance: confirmadas por el beneficiario sobre el total de entregas vigentes de la jornada.
  const avance = (id) => {
    if (!todasEntregas) return SIN_DATO;
    const propias = todasEntregas.filter((e) => e.jornada_id === id && !e.anulado_en);
    return propias.length === 0 ? "sin entregas" : `${propias.filter((e) => e.estado === "confirmada").length} de ${propias.length}`;
  };
  const nombrePrograma = (id) => programas.find((p) => p.id === id)?.nombre ?? SIN_DATO;

  return (
    <div>
      <Encabezado titulo="Jornadas de entrega">
        Organice programas y jornadas por zona. La lista de candidatos orienta por puntaje y nunca excluye a nadie.
      </Encabezado>

      {aviso && <Aviso titulo={aviso} />}
      {error && <Aviso titulo="No se pudo completar la acción" tono="alarma" rol="alert">{error}</Aviso>}

      {puedeOperar && (
        <details className="mb-8 border-y border-regla">
          <summary className="flex min-h-11 cursor-pointer items-center py-2 text-base font-semibold">Crear programa o jornada</summary>
          <div className="grid gap-8 pb-6 pt-2 md:grid-cols-2">
            <form onSubmit={crearPrograma} className="grid content-start gap-4">
              <h2 className="m-0 text-lg">Nuevo programa</h2>
              <Campo etiqueta="Nombre del programa">
                {(c) => <Entrada {...c} required value={progNombre} onChange={(e) => setProgNombre(e.target.value)} />}
              </Campo>
              <Campo etiqueta="Tipo de apoyo">
                {(c) => <Entrada {...c} required value={progTipo} onChange={(e) => setProgTipo(e.target.value)} />}
              </Campo>
              <div className="grid max-w-formulario grid-cols-2 gap-4">
                <Campo etiqueta="Inicio">
                  {(c) => <Entrada {...c} type="date" required value={progInicio} onChange={(e) => setProgInicio(e.target.value)} />}
                </Campo>
                <Campo etiqueta="Fin">
                  {(c) => <Entrada {...c} type="date" required value={progFin} onChange={(e) => setProgFin(e.target.value)} />}
                </Campo>
              </div>
              <div>
                <Boton type="submit" variante="secundario" enviando={enviando}>
                  {enviando ? "Guardando" : "Crear programa"}
                </Boton>
              </div>
            </form>

            <form onSubmit={crearJornada} className="grid content-start gap-4">
              <h2 className="m-0 text-lg">Nueva jornada</h2>
              <Campo etiqueta="Nombre de la jornada">
                {(c) => <Entrada {...c} required value={jorNombre} onChange={(e) => setJorNombre(e.target.value)} />}
              </Campo>
              <Campo etiqueta="Programa">
                {(c) => (
                  <Seleccion {...c} value={jorPrograma} onChange={(e) => setJorPrograma(e.target.value)}>
                    {programas.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.nombre} ({p.tipo_apoyo})
                      </option>
                    ))}
                  </Seleccion>
                )}
              </Campo>
              <div className="grid max-w-formulario grid-cols-2 gap-4">
                <Campo etiqueta="Zona">
                  {(c) => (
                    <Seleccion {...c} value={jorZona} onChange={(e) => setJorZona(e.target.value)}>
                      {zonas.map((z) => (
                        <option key={z.codigo} value={z.codigo}>
                          {z.codigo} ({z.ciudad})
                        </option>
                      ))}
                    </Seleccion>
                  )}
                </Campo>
                <Campo etiqueta="Fecha">
                  {(c) => <Entrada {...c} type="date" required value={jorFecha} onChange={(e) => setJorFecha(e.target.value)} />}
                </Campo>
              </div>
              <div>
                <Boton type="submit" enviando={enviando}>
                  {enviando ? "Guardando" : "Crear jornada"}
                </Boton>
              </div>
            </form>
          </div>
        </details>
      )}

      {cargando ? (
        <Cargando mensaje="Cargando jornadas" />
      ) : jornadas.length === 0 ? (
        <Vacio>{TEXTOS.vacio}</Vacio>
      ) : (
        <section aria-labelledby="titulo-lista">
          <h2 id="titulo-lista" className="mt-0 text-lg">
            Jornadas por fecha <span className="cifras font-normal text-secundario">({ordenadas.length})</span>
          </h2>
          <ul className="m-0 list-none border-t border-tinta p-0 md:hidden">
            {ordenadas.map((j) => {
              const activa = seleccionada?.id === j.id;
              return (
                <li key={j.id} className={cn("flex items-center justify-between gap-3 border-b border-regla py-3", activa && "bg-cielo-fondo px-2")}>
                  <div className="min-w-0">
                    <span className="cifras inline-block rounded-pildora border border-cielo bg-cielo-fondo px-2.5 py-0.5 text-xs">{formatearFecha(j.fecha)}</span>
                    <p className="m-0 mt-1 font-semibold">{j.nombre}</p>
                    <p className="m-0 text-sm text-secundario">
                      {j.zona_codigo} · confirmadas <span className="cifras">{avance(j.id)}</span>
                    </p>
                  </div>
                  <Boton variante="secundario" aria-label={`Ver ${j.nombre}`} aria-pressed={activa} onClick={() => cargarDetalle(j)}>
                    Ver
                  </Boton>
                </li>
              );
            })}
          </ul>
          <div className="relative overflow-x-auto max-md:hidden" role="region" aria-label="Tabla de jornadas" tabIndex={0}>
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="border-b border-tinta text-left text-xs uppercase tracking-[0.1em]">
                  <th scope="col" className="py-2 pr-4 font-semibold">Fecha</th>
                  <th scope="col" className="py-2 pr-4 font-semibold">Jornada</th>
                  <th scope="col" className="py-2 pr-4 font-semibold">Zona</th>
                  <th scope="col" className="py-2 pr-4 font-semibold max-md:hidden">Programa</th>
                  <th scope="col" className="py-2 pr-4 text-right font-semibold">Confirmadas</th>
                  <th scope="col" className="py-2 font-semibold"><span className="sr-only">Acción</span></th>
                </tr>
              </thead>
              <tbody>
                {ordenadas.map((j) => {
                  const activa = seleccionada?.id === j.id;
                  return (
                    <tr key={j.id} className={cn("border-b border-regla", activa && "bg-cielo-fondo font-semibold")}>
                      <td className="py-2 pr-4">
                        <span className="cifras inline-block rounded-pildora border border-cielo bg-cielo-fondo px-2.5 py-0.5 text-xs whitespace-nowrap">{formatearFecha(j.fecha)}</span>
                      </td>
                      <td className="py-2 pr-4">{j.nombre}</td>
                      <td className="py-2 pr-4 whitespace-nowrap">{j.zona_codigo}</td>
                      <td className="py-2 pr-4 max-md:hidden">{nombrePrograma(j.programa_id)}</td>
                      <td className="cifras py-2 pr-4 text-right whitespace-nowrap">{avance(j.id)}</td>
                      <td className="py-2 text-right">
                        <Boton variante="secundario" aria-label={`Ver ${j.nombre}`} aria-pressed={activa} onClick={() => cargarDetalle(j)}>
                          Ver
                        </Boton>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {seleccionada && (
        <section ref={detalle} tabIndex={-1} aria-labelledby="titulo-detalle" className="mt-10 border-t-2 border-cielo pt-4 outline-none">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="m-0 text-xs font-semibold uppercase tracking-[0.15em] text-secundario">Detalle de la jornada</p>
              <h2 id="titulo-detalle" className="mt-1 mb-1 text-lg">
                {seleccionada.nombre}
              </h2>
              <p className="m-0 text-sm text-secundario">
                {seleccionada.zona_codigo} · {formatearFecha(seleccionada.fecha)} · {nombrePrograma(seleccionada.programa_id)}
              </p>
            </div>
            <Boton variante="texto" onClick={() => setSeleccionada(null)}>
              Cerrar detalle
            </Boton>
          </div>

          <h3 className="mt-6 mb-1 text-base font-semibold">Candidatos, de menor a mayor probabilidad de haber recibido</h3>
          <p className="m-0 mb-2 text-sm text-secundario">El puntaje ordena; incluir o no a cada persona es decisión de quien revisa.</p>
          {candidatos.length === 0 ? (
            <Vacio>No hay beneficiarios registrados en esta zona.</Vacio>
          ) : (
            <ul className="m-0 list-none p-0">
              {candidatos.map((c) => {
                const negocio = (c.negocios ?? []).join(", ") || c.negocio || "Negocio sin nombre registrado";
                const motivos = (c.motivos ?? []).map((m) => `${m.razon ?? m.tipo}${m.origen === "propia" ? "" : " (evidencia de otra entidad)"}`);
                return (
                <li key={c.beneficiario_id} className="flex flex-wrap items-center justify-between gap-3 border-b border-regla py-3">
                  <div className="min-w-0">
                    <p className="m-0 font-semibold">{negocio}</p>
                    <p className="m-0 text-sm text-secundario">
                      Probabilidad de haber recibido: <span className="cifras text-tinta">{formatearProporcion(c.probabilidad ?? 0)}</span> · Declarado: {c.declarado || SIN_DATO}
                    </p>
                    {motivos.length > 0 && <p className="m-0 text-sm text-secundario">Motivos: {motivos.join("; ")}</p>}
                    {c.advertencia && <p className="m-0 text-sm text-alarma">{c.advertencia}</p>}
                  </div>
                  {puedeOperar && (
                    <Boton variante="secundario" aria-label={`Incluir ${negocio} en la jornada`} onClick={() => incluirBeneficiario(c.beneficiario_id)} enviando={enviando}>
                      Incluir en la jornada
                    </Boton>
                  )}
                </li>
                );
              })}
            </ul>
          )}

          <div className="mt-8 flex flex-wrap items-end justify-between gap-4">
            <h3 className="m-0 text-base font-semibold">
              Entregas de la jornada <span className="cifras font-normal text-secundario">({entregasJornada.length})</span>
            </h3>
            {puedeOperar && entregadores.length > 0 && (
              <Campo etiqueta="Entregador para asignar" className="w-72">
                {(c) => (
                  <Seleccion {...c} value={entregadorElegido} onChange={(e) => setEntregadorElegido(e.target.value)}>
                    {entregadores.map((e) => (
                      <option key={e.id} value={e.id}>
                        {e.nombre ?? `Entregador ${abreviarCodigo(e.id)}`}
                      </option>
                    ))}
                  </Seleccion>
                )}
              </Campo>
            )}
          </div>
          {entregasJornada.length === 0 ? (
            <Vacio>Todavía no hay entregas en esta jornada. Incluya candidatos para crearlas.</Vacio>
          ) : (
            <ul className="m-0 mt-2 list-none p-0">
              {entregasJornada.map((ent) => (
                <li key={ent.id} className="flex min-h-11 flex-wrap items-center justify-between gap-3 border-b border-regla py-2 text-sm">
                  <span className="flex flex-wrap items-center gap-3">
                    <EtiquetaEstado estado={claveDeEstado(ent)} />
                    <span className="cifras text-secundario">Entrega {abreviarCodigo(ent.id)}</span>
                  </span>
                  {puedeOperar && (ent.estado === "programada" || ent.estado === "asignada") && (
                    <Boton variante="secundario" onClick={() => asignarEntregador(ent.id)} enviando={enviando}>
                      {ent.estado === "asignada" ? "Cambiar entregador" : "Asignar entregador"}
                    </Boton>
                  )}
                </li>
              ))}
            </ul>
          )}

          {puedeOperar && (
            <form onSubmit={cancelarJornada} className="mt-10 grid gap-3 border-t border-regla pt-4">
              <h3 className="m-0 text-base font-semibold">Cancelar la jornada</h3>
              <p className="m-0 text-sm text-secundario">La jornada queda anulada con su motivo; no se borra.</p>
              <Campo etiqueta="Motivo de la cancelación">
                {(c) => <Entrada {...c} required value={motivoCancel} onChange={(e) => setMotivoCancel(e.target.value)} />}
              </Campo>
              <div>
                <Boton type="submit" variante="alarma" enviando={enviando}>
                  Cancelar jornada
                </Boton>
              </div>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
