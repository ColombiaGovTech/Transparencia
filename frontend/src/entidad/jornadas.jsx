// Gestión de programas, jornadas, candidatos ordenados por puntaje y asignación de entregadores (#18).
import { useCallback, useEffect, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { sesionActual } from "../comun/sesion.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Estado } from "../comun/ui/estado.jsx";
import { TEXTOS } from "./roles.js";

export default function Jornadas() {
  const rol = sesionActual()?.rol;
  const puedeOperar = rol === "entidad" || rol === "admin";

  const [programas, setProgramas] = useState([]);
  const [jornadas, setJornadas] = useState([]);
  const [zonas, setZonas] = useState([]);
  const [entregadores, setEntregadores] = useState([]);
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

  const cargarBase = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const [p, j, z, ent] = await Promise.all([
        obtener("/api/entregas/programas"),
        obtener("/api/entregas/jornadas"),
        obtener("/api/observatorio/zonas").catch(() => ({ datos: [] })),
        obtener("/api/identidad/entregadores").catch(() => ({ datos: [] })),
      ]);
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

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-tinta">Jornadas de entrega</h1>
        <p className="text-sm text-secundario">
          Organice programas y jornadas por zona. La lista de candidatos orienta por puntaje y nunca excluye a nadie.
        </p>
      </div>

      {aviso && (
        <div role="status" className="rounded-lg border border-marca/40 bg-marca/10 px-4 py-3 text-sm text-tinta">
          {aviso}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-lg border border-alarma bg-alarma-fondo px-4 py-3 text-sm text-alarma">
          {error}
        </div>
      )}

      {puedeOperar && (
        <div className="grid gap-4 md:grid-cols-2">
          <form onSubmit={crearPrograma} className="space-y-3 rounded-xl border border-regla bg-panel p-4">
            <h2 className="font-semibold text-tinta">Nuevo programa</h2>
            <input
              type="text"
              required
              value={progNombre}
              onChange={(e) => setProgNombre(e.target.value)}
              placeholder="Nombre del programa"
              className="w-full rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
            />
            <input
              type="text"
              required
              value={progTipo}
              onChange={(e) => setProgTipo(e.target.value)}
              placeholder="Tipo de apoyo"
              className="w-full rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                type="date"
                required
                value={progInicio}
                onChange={(e) => setProgInicio(e.target.value)}
                className="rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
              />
              <input
                type="date"
                required
                value={progFin}
                onChange={(e) => setProgFin(e.target.value)}
                className="rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
              />
            </div>
            <Boton type="submit" variante="secundario" enviando={enviando}>
              Crear programa
            </Boton>
          </form>

          <form onSubmit={crearJornada} className="space-y-3 rounded-xl border border-regla bg-panel p-4">
            <h2 className="font-semibold text-tinta">Nueva jornada</h2>
            <input
              type="text"
              required
              value={jorNombre}
              onChange={(e) => setJorNombre(e.target.value)}
              placeholder="Nombre de la jornada"
              className="w-full rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
            />
            <div className="grid grid-cols-2 gap-2">
              <select
                value={jorPrograma}
                onChange={(e) => setJorPrograma(e.target.value)}
                className="rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
              >
                {programas.map((p) => (
                  <option key={p.id} value={p.id}>{p.nombre} ({p.tipo_apoyo})</option>
                ))}
              </select>
              <select
                value={jorZona}
                onChange={(e) => setJorZona(e.target.value)}
                className="rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
              >
                {zonas.map((z) => (
                  <option key={z.codigo} value={z.codigo}>{z.codigo} ({z.ciudad})</option>
                ))}
              </select>
            </div>
            <input
              type="date"
              required
              value={jorFecha}
              onChange={(e) => setJorFecha(e.target.value)}
              className="w-full rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
            />
            <Boton type="submit" enviando={enviando}>
              Crear jornada
            </Boton>
          </form>
        </div>
      )}

      {cargando ? (
        <Estado tipo="cargando" mensaje="Cargando jornadas..." />
      ) : jornadas.length === 0 ? (
        <Estado tipo="vacio" mensaje={TEXTOS.vacio} />
      ) : (
        <div className="space-y-3">
          {jornadas.map((j) => (
            <article key={j.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-regla bg-panel p-4">
              <div>
                <p className="font-semibold text-tinta">{j.nombre}</p>
                <p className="text-xs text-secundario">Zona: {j.zona_codigo} · Fecha: {j.fecha}</p>
              </div>
              <Boton variante="secundario" onClick={() => cargarDetalle(j)}>
                Ver candidatos y entregas
              </Boton>
            </article>
          ))}
        </div>
      )}

      {seleccionada && (
        <section className="space-y-4 rounded-xl border-2 border-marca bg-panel p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold text-tinta">
              {seleccionada.nombre} ({seleccionada.zona_codigo})
            </h2>
            <Boton variante="texto" onClick={() => setSeleccionada(null)}>
              Cerrar detalle
            </Boton>
          </div>

          <div>
            <h3 className="font-semibold text-tinta">Candidatos ordenados por puntaje (menor a mayor)</h3>
            {candidatos.length === 0 ? (
              <p className="mt-1 text-sm text-secundario">No hay beneficiarios en esta zona.</p>
            ) : (
              <div className="mt-2 space-y-2">
                {candidatos.map((c) => (
                  <div key={c.beneficiario_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-regla bg-fondo p-3 text-sm">
                    <div>
                      <p className="font-medium text-tinta">
                        {c.negocio} · Puntaje: {Math.round((c.probabilidad ?? 0) * 100)} %
                      </p>
                      <p className="text-xs text-secundario">Declarado: {c.declarado || "sin dato"}</p>
                      {c.advertencia && <p className="text-xs text-alarma">{c.advertencia}</p>}
                    </div>
                    {puedeOperar && (
                      <Boton variante="secundario" onClick={() => incluirBeneficiario(c.beneficiario_id)} enviando={enviando}>
                        Incluir en jornada
                      </Boton>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold text-tinta">Entregas de la jornada ({entregasJornada.length})</h3>
              {puedeOperar && entregadores.length > 0 && (
                <select
                  value={entregadorElegido}
                  onChange={(e) => setEntregadorElegido(e.target.value)}
                  className="rounded-md border border-control bg-fondo px-3 py-1.5 text-sm text-tinta"
                >
                  {entregadores.map((e) => (
                    <option key={e.id} value={e.id}>Entregador {e.id.slice(0, 8)}</option>
                  ))}
                </select>
              )}
            </div>
            <div className="mt-2 space-y-2">
              {entregasJornada.map((ent) => (
                <div key={ent.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-regla bg-fondo p-3 text-sm">
                  <span>Entrega {ent.id.slice(0, 8)} · Estado: <strong>{ent.estado}</strong></span>
                  {puedeOperar && (ent.estado === "programada" || ent.estado === "asignada") && (
                    <Boton variante="secundario" onClick={() => asignarEntregador(ent.id)} enviando={enviando}>
                      Asignar entregador
                    </Boton>
                  )}
                </div>
              ))}
            </div>
          </div>

          {puedeOperar && (
            <form onSubmit={cancelarJornada} className="flex flex-wrap gap-2 border-t border-regla pt-3">
              <input
                type="text"
                required
                value={motivoCancel}
                onChange={(e) => setMotivoCancel(e.target.value)}
                placeholder="Motivo para cancelar la jornada"
                className="flex-1 rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
              />
              <Boton type="submit" variante="alarma" enviando={enviando}>
                Cancelar jornada
              </Boton>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
