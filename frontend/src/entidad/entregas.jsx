// Entregas de la entidad y resolución humana de entregas observadas (#19).
import { useCallback, useEffect, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { sesionActual } from "../comun/sesion.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Estado } from "../comun/ui/estado.jsx";
import { TEXTOS } from "./roles.js";

export default function Entregas() {
  const rol = sesionActual()?.rol;
  const puedeOperar = rol === "entidad" || rol === "admin";

  const [filas, setFilas] = useState([]);
  const [filtro, setFiltro] = useState("todas");
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [enviando, setEnviando] = useState(false);
  const [abierta, setAbierta] = useState(null);
  const [resultado, setResultado] = useState("se_desestima");
  const [motivo, setMotivo] = useState("");

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const r = await obtener("/api/entregas/entregas");
      setFilas(r?.datos ?? []);
    } catch (e) {
      setError(e.message || "No se pudieron cargar las entregas.");
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  async function resolver(e, id) {
    e.preventDefault();
    if (!motivo.trim()) return;
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      await enviar(`/api/entregas/entregas/${id}/resolucion`, {
        cuerpo: { resultado, motivo: motivo.trim() },
      });
      setAbierta(null);
      setMotivo("");
      setAviso("Observación resuelta y registrada en el historial.");
      await cargar();
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  const visibles = filtro === "todas" ? filas : filas.filter((f) => f.estado === filtro);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-tinta">Entregas</h1>
          <p className="text-sm text-secundario">Seguimiento de estados y revisión humana de entregas observadas.</p>
        </div>
        <select
          aria-label="Filtrar por estado"
          value={filtro}
          onChange={(e) => setFiltro(e.target.value)}
          className="rounded-md border border-control bg-panel px-3 py-2 text-sm text-tinta"
        >
          <option value="todas">Todos los estados ({filas.length})</option>
          <option value="programada">Programada</option>
          <option value="asignada">Asignada</option>
          <option value="en_camino">En camino</option>
          <option value="reportada">Reportada</option>
          <option value="confirmada">Confirmada</option>
          <option value="observada">Observada</option>
        </select>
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

      {cargando ? (
        <Estado tipo="cargando" mensaje="Cargando entregas..." />
      ) : visibles.length === 0 ? (
        <Estado tipo="vacio" mensaje={TEXTOS.vacio} />
      ) : (
        <div className="space-y-3">
          {visibles.map((f) => (
            <article key={f.id} className="rounded-xl border border-regla bg-panel p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="font-semibold text-tinta">Entrega {f.id.slice(0, 8)} · Estado: {f.estado}</p>
                  <p className="text-xs text-secundario">
                    Jornada: {f.jornada_id?.slice(0, 8)} · Beneficiario: {f.beneficiario_id?.slice(0, 8)}
                  </p>
                </div>
                {puedeOperar && f.estado === "observada" && (
                  <Boton variante="secundario" onClick={() => setAbierta(abierta === f.id ? null : f.id)}>
                    {abierta === f.id ? "Cancelar" : "Resolver observación"}
                  </Boton>
                )}
              </div>
              {abierta === f.id && (
                <form onSubmit={(e) => resolver(e, f.id)} className="mt-3 space-y-2 border-t border-regla pt-3">
                  <select
                    value={resultado}
                    onChange={(e) => setResultado(e.target.value)}
                    className="w-full rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
                  >
                    <option value="se_desestima">Desestimar observación (vuelve al estado previo)</option>
                    <option value="se_sostiene">Sostener observación (sigue en revisión)</option>
                  </select>
                  <input
                    type="text"
                    required
                    maxLength={500}
                    value={motivo}
                    onChange={(e) => setMotivo(e.target.value)}
                    placeholder="Motivo de la resolución humana"
                    className="w-full rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
                  />
                  <Boton type="submit" enviando={enviando}>
                    Guardar resolución
                  </Boton>
                </form>
              )}
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
