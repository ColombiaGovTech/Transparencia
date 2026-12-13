// Área del comerciante: QR opaco con revocación (#24), aceptaciones pendientes (#25) y Mis apoyos (#19).
import { useCallback, useEffect, useRef, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { cn } from "../comun/ui/cn.js";
import { ContenidoDeDialogo, Dialogo } from "../comun/ui/dialogo.jsx";
import { Aviso, Cargando, Vacio } from "../comun/ui/estado.jsx";
import { EtiquetaEstado } from "../comun/ui/etiqueta-estado.jsx";
import { formatearFecha } from "../comun/formato.js";
import { Encabezado } from "../comun/ui/encabezado.jsx";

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
  const [revocando, setRevocando] = useState(false);
  const botonRevocar = useRef(null);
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
      setRevocando(false);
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
    <div>
      <Encabezado
        titulo="Mi QR y mis apoyos"
        acciones={
          <Boton variante="secundario" onClick={cargar} disabled={cargando}>
            Actualizar
          </Boton>
        }
      >
        Muestre su QR al entregador y confirme las entregas que recibió.
      </Encabezado>

      {aviso && <Aviso titulo={aviso} />}
      {error && <Aviso titulo="No se pudo completar la acción" tono="alarma" rol="alert">{error}</Aviso>}

      {cargando ? (
        <Cargando mensaje="Cargando su QR y sus apoyos" />
      ) : (
        <>
          {pendientes.length > 0 && (
            <section aria-labelledby="titulo-pendientes" className="mb-10 border-t-2 border-tinta pt-3">
              <h2 id="titulo-pendientes" className="mt-0 text-lg">Entregas por confirmar</h2>
              <p className="m-0 mb-2 text-sm text-secundario">El entregador escaneó su QR. Confirme solo si recibió el apoyo.</p>
              <ul className="m-0 list-none p-0">
                {pendientes.map((p) => (
                  <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-regla py-3">
                    <div className="min-w-0">
                      <p className="m-0 font-semibold">{p.apoyo}</p>
                      <p className="m-0 text-sm text-secundario">
                        {p.entidad} · {p.negocio}
                      </p>
                    </div>
                    <Boton onClick={() => aceptarEntrega(p.id)} enviando={enviando}>
                      {enviando ? "Guardando" : "Sí, la recibí"}
                    </Boton>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section aria-labelledby="titulo-qr" className="mb-10">
            <h2 id="titulo-qr" className="mt-0 text-lg">Mi código QR</h2>
            {qr?.estado === "vigente" && qr?.codigo ? (
              <div className="grid justify-items-start gap-3">
                {qr.svg && (
                  <div
                    role="img"
                    aria-label="Código QR personal"
                    className="w-fit bg-inverso leading-none"
                    dangerouslySetInnerHTML={{ __html: qr.svg }}
                  />
                )}
                <p className="cifras m-0 text-base tracking-wider">{qr.codigo}</p>
                <p className="m-0 max-w-[30rem] text-sm text-secundario">Código opaco: no contiene su documento, su nombre ni su teléfono.</p>
                <Boton ref={botonRevocar} variante="texto" onClick={() => setRevocando(true)}>
                  Perdí mi celular o creo que copiaron mi QR
                </Boton>
              </div>
            ) : (
              <Vacio>
                {qr?.estado === "revocado"
                  ? "Su QR fue revocado o su registro fue anulado: no tiene un QR vigente."
                  : "Todavía no tiene un QR emitido para esta sesión."}
              </Vacio>
            )}
          </section>

          <Dialogo open={revocando} onOpenChange={setRevocando}>
            <ContenidoDeDialogo origen={botonRevocar} titulo="Revocar su QR" descripcion="El QR actual deja de servir y recibe uno nuevo de inmediato.">
              <form onSubmit={revocarQr} className="grid gap-4">
                <Campo etiqueta="Motivo" ayuda="Por ejemplo: perdí el celular.">
                  {(c) => <Entrada {...c} required maxLength={300} value={motivoRevocar} onChange={(e) => setMotivoRevocar(e.target.value)} />}
                </Campo>
                <div>
                  <Boton type="submit" variante="alarma" enviando={enviando}>
                    {enviando ? "Guardando" : "Revocar y emitir uno nuevo"}
                  </Boton>
                </div>
              </form>
            </ContenidoDeDialogo>
          </Dialogo>

          <section aria-labelledby="titulo-apoyos">
            <h2 id="titulo-apoyos" className="mt-0 text-lg">Mis apoyos</h2>
            {apoyos.length === 0 ? (
              <Vacio>Todavía no tiene entregas registradas en Mis apoyos.</Vacio>
            ) : (
              <ul className="m-0 list-none border-t border-tinta p-0">
                {apoyos.map((a) => {
                  const abierto = reporteAbierto === a.id;
                  return (
                    <li key={a.id} className={cn("border-b border-regla py-3", abierto && "bg-hundido px-3")}>
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <div className="min-w-0">
                          <p className="m-0 font-semibold">{a.apoyo}</p>
                          <p className="m-0 text-sm text-secundario">
                            {a.entidad} · {a.fecha ? formatearFecha(a.fecha) : "Sin fecha"}
                          </p>
                          <EtiquetaEstado className="mt-1" estado={a.estado} texto={ETIQUETA_ESTADO[a.estado] ?? a.estado} />
                        </div>
                        {a.puede_reportar && (
                          <Boton variante="secundario" aria-expanded={abierto} onClick={() => setReporteAbierto(abierto ? null : a.id)}>
                            {abierto ? "Cerrar" : "Reportar un problema"}
                          </Boton>
                        )}
                      </div>
                      {abierto && (
                        <form onSubmit={(e) => enviarObservacion(e, a.id)} className="mt-3 grid gap-4">
                          <Campo etiqueta="Qué pasó">
                            {(c) => (
                              <Seleccion {...c} value={motivoObs} onChange={(e) => setMotivoObs(e.target.value)}>
                                <option value="no_recibi">No recibí esta entrega</option>
                                <option value="problema">Otro problema con la entrega</option>
                              </Seleccion>
                            )}
                          </Campo>
                          <Campo etiqueta="Cuéntenos brevemente" ayuda="Lo revisará una persona de la entidad.">
                            {(c) => <Entrada {...c} required maxLength={280} value={notaObs} onChange={(e) => setNotaObs(e.target.value)} />}
                          </Campo>
                          <div>
                            <Boton type="submit" variante="alarma" enviando={enviando}>
                              {enviando ? "Guardando" : "Enviar reporte"}
                            </Boton>
                          </div>
                        </form>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </>
      )}
    </div>
  );
}
