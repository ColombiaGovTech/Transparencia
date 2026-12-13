// Área del comerciante: QR opaco con revocación (#24), aceptaciones pendientes (#25) y Mis apoyos (#19).
import { useCallback, useEffect, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Estado } from "../comun/ui/estado.jsx";

function claveIdem() {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

const ETIQUETA_ESTADO = {
  en_camino: "En camino (escaneo pendiente)",
  reportada: "Reportada por el entregador",
  confirmada: "Confirmada por beneficiario",
  observada: "En revisión (observada)",
};

export default function MiRegistro() {
  const [qr, setQr] = useState(null);
  const [pendientes, setPendientes] = useState([]);
  const [apoyos, setApoyos] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [motivoRevocar, setMotivoRevocar] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [reporteAbierto, setReporteAbierto] = useState(null);
  const [motivoObs, setMotivoObs] = useState("no_recibi");
  const [notaObs, setNotaObs] = useState("");

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const [infoQr, listaPend, listaApoyos] = await Promise.all([
        obtener("/api/registro/mi-qr").catch(() => null),
        obtener("/api/entregas/mis-apoyos/pendientes").catch(() => ({ datos: [] })),
        obtener("/api/entregas/mis-apoyos").catch(() => ({ datos: [] })),
      ]);
      setQr(infoQr);
      setPendientes(listaPend?.datos ?? []);
      setApoyos(listaApoyos?.datos ?? []);
    } catch (e) {
      setError(e.message || "No se pudo cargar su información.");
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  async function revocarQr(e) {
    e.preventDefault();
    if (!motivoRevocar.trim()) return;
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      await enviar("/api/registro/mi-qr/revocacion", { cuerpo: { motivo: motivoRevocar.trim() } });
      setMotivoRevocar("");
      setAviso("Su QR anterior fue revocado y ya tiene uno nuevo vigente.");
      await cargar();
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function aceptarEntrega(id) {
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      await enviar(`/api/entregas/mis-apoyos/${id}/aceptacion`, {
        cabeceras: { "Idempotency-Key": claveIdem() },
      });
      setAviso("Entrega confirmada desde su sesión.");
      await cargar();
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function enviarObservacion(e, id) {
    e.preventDefault();
    if (!notaObs.trim()) return;
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      await enviar(`/api/entregas/mis-apoyos/${id}/observacion`, {
        cuerpo: { motivo: motivoObs, nota: notaObs.trim() },
        cabeceras: { "Idempotency-Key": claveIdem() },
      });
      setReporteAbierto(null);
      setNotaObs("");
      setAviso("Su reporte quedó registrado para revisión humana.");
      await cargar();
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-tinta">Mi perfil, QR y apoyos</h1>
          <p className="text-sm text-secundario">Muestre su QR al entregador y confirme sus entregas recibidas.</p>
        </div>
        <Boton variante="secundario" onClick={cargar} disabled={cargando}>
          Actualizar
        </Boton>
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
        <Estado tipo="cargando" mensaje="Cargando su QR y sus apoyos..." />
      ) : (
        <>
          {pendientes.length > 0 && (
            <section className="space-y-3 rounded-xl border-2 border-marca bg-panel p-5">
              <h2 className="text-lg font-semibold text-tinta">Confirmaciones pendientes</h2>
              {pendientes.map((p) => (
                <div key={p.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-regla bg-fondo p-4">
                  <div>
                    <p className="font-semibold text-tinta">{p.apoyo} — {p.entidad}</p>
                    <p className="text-sm text-secundario">Negocio: {p.negocio}. Escaneo válido pendiente de su aceptación.</p>
                  </div>
                  <Boton onClick={() => aceptarEntrega(p.id)} enviando={enviando}>
                    Aceptar entrega
                  </Boton>
                </div>
              ))}
            </section>
          )}

          <section className="rounded-xl border border-regla bg-panel p-5">
            <h2 className="text-lg font-semibold text-tinta">Mi código QR personal</h2>
            {qr?.estado === "vigente" && qr?.codigo ? (
              <div className="mt-4 grid gap-6 md:grid-cols-2">
                <div className="flex flex-col items-center justify-center rounded-lg border border-regla bg-white p-4">
                  {qr.svg && (
                    <div
                      className="mx-auto w-48 max-w-full"
                      aria-label="Código QR personal"
                      dangerouslySetInnerHTML={{ __html: qr.svg }}
                    />
                  )}
                  <code className="mt-3 rounded bg-hundido px-3 py-1.5 font-mono text-sm tracking-wider text-tinta">
                    {qr.codigo}
                  </code>
                  <p className="mt-2 text-center text-xs text-secundario">
                    Identificador opaco de 26 caracteres. No contiene documento, nombre ni teléfono.
                  </p>
                </div>
                <form onSubmit={revocarQr} className="flex flex-col justify-between gap-3">
                  <div>
                    <h3 className="font-semibold text-tinta">Revocar y emitir uno nuevo</h3>
                    <p className="mt-1 text-sm text-secundario">
                      Si perdió su teléfono o sospecha copia, revoque este QR indicando el motivo.
                    </p>
                    <label className="mt-3 block text-sm font-medium text-tinta" htmlFor="motivo-qr">
                      Motivo de revocación *
                    </label>
                    <input
                      id="motivo-qr"
                      type="text"
                      maxLength={300}
                      required
                      value={motivoRevocar}
                      onChange={(e) => setMotivoRevocar(e.target.value)}
                      placeholder="Ej. Perdí el celular"
                      className="mt-1 w-full rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
                    />
                  </div>
                  <Boton type="submit" variante="alarma" enviando={enviando}>
                    Revocar QR actual
                  </Boton>
                </form>
              </div>
            ) : (
              <p className="mt-2 text-sm text-secundario">
                {qr?.estado === "revocado"
                  ? "Su QR fue revocado o su registro fue anulado y no tiene un QR vigente."
                  : "Todavía no tiene un QR emitido para esta sesión."}
              </p>
            )}
          </section>

          <section className="rounded-xl border border-regla bg-panel p-5">
            <h2 className="text-lg font-semibold text-tinta">Mis apoyos</h2>
            {apoyos.length === 0 ? (
              <p className="mt-2 text-sm text-secundario">Todavía no tiene entregas registradas en Mis apoyos.</p>
            ) : (
              <div className="mt-3 space-y-3">
                {apoyos.map((a) => (
                  <article key={a.id} className="rounded-lg border border-regla bg-fondo p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <p className="font-semibold text-tinta">{a.apoyo} — {a.entidad}</p>
                        <p className="text-xs text-secundario">
                          Estado: {ETIQUETA_ESTADO[a.estado] ?? a.estado} · Fecha: {a.fecha || "Sin fecha"}
                        </p>
                      </div>
                      {a.puede_reportar && (
                        <Boton
                          variante="secundario"
                          onClick={() => setReporteAbierto(reporteAbierto === a.id ? null : a.id)}
                        >
                          {reporteAbierto === a.id ? "Cancelar reporte" : "Reportar problema"}
                        </Boton>
                      )}
                    </div>
                    {reporteAbierto === a.id && (
                      <form onSubmit={(e) => enviarObservacion(e, a.id)} className="mt-3 space-y-2 border-t border-regla pt-3">
                        <select
                          value={motivoObs}
                          onChange={(e) => setMotivoObs(e.target.value)}
                          className="w-full rounded-md border border-control bg-panel px-3 py-2 text-sm text-tinta"
                        >
                          <option value="no_recibi">No recibí esta entrega</option>
                          <option value="problema">Reportar un problema</option>
                        </select>
                        <input
                          type="text"
                          required
                          maxLength={280}
                          value={notaObs}
                          onChange={(e) => setNotaObs(e.target.value)}
                          placeholder="Describa brevemente lo ocurrido"
                          className="w-full rounded-md border border-control bg-panel px-3 py-2 text-sm text-tinta"
                        />
                        <Boton type="submit" variante="alarma" enviando={enviando}>
                          Enviar reporte
                        </Boton>
                      </form>
                    )}
                  </article>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
