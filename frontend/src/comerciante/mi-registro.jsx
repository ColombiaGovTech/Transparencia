// Área del comerciante: QR opaco con revocación (#24), aceptaciones pendientes (#25) y Mis apoyos (#19).
import { useCallback, useEffect, useRef, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { cn } from "../comun/ui/cn.js";
import { ContenidoDeDialogo, Dialogo } from "../comun/ui/dialogo.jsx";
import { Aviso, Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { EtiquetaEstado } from "../comun/ui/etiqueta-estado.jsx";
import { formatearFecha, formatearFechaHora } from "../comun/formato.js";
import { Encabezado } from "../comun/ui/encabezado.jsx";
import { FOTOS } from "../comun/fotos.js";

function claveIdem() {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}


export default function MiRegistro() {
  const [qr, setQr] = useState(null);
  const [pendientes, setPendientes] = useState([]);
  const [apoyos, setApoyos] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [motivoRevocar, setMotivoRevocar] = useState("");
  const [revocando, setRevocando] = useState(false);
  const [fallos, setFallos] = useState({});
  const [consultadoEn, setConsultadoEn] = useState(null);
  const botonRevocar = useRef(null);
  const [enviando, setEnviando] = useState(false);
  const [reporteAbierto, setReporteAbierto] = useState(null);
  const [motivoObs, setMotivoObs] = useState("no_recibi");
  const [notaObs, setNotaObs] = useState("");

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      // Cada consulta por separado: una caída de red no puede leerse como "no tiene QR" ni
      // como "no tiene apoyos". Lo que falló se dice y se ofrece Reintentar.
      const fallo = {};
      const [infoQr, listaPend, listaApoyos] = await Promise.all([
        obtener("/api/registro/mi-qr").catch((e) => ((fallo.qr = e), null)),
        obtener("/api/entregas/mis-apoyos/pendientes").catch((e) => ((fallo.pendientes = e), null)),
        obtener("/api/entregas/mis-apoyos").catch((e) => ((fallo.apoyos = e), null)),
      ]);
      setFallos(fallo);
      if (!fallo.qr) setQr(infoQr);
      if (!fallo.pendientes) setPendientes(listaPend?.datos ?? []);
      if (!fallo.apoyos) setApoyos(listaApoyos?.datos ?? []);
      setConsultadoEn(new Date().toISOString());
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
        foto={FOTOS.caliChontaduroBandeja}
        acciones={
          <Boton variante="secundario" onClick={cargar} disabled={cargando}>
            Actualizar
          </Boton>
        }
      >
        Muestre su QR al entregador y confirme las entregas que recibió.
      </Encabezado>

      {aviso && <Aviso titulo={aviso} />}
      {error && !revocando && <Aviso titulo="No se pudo completar la acción" tono="alarma" rol="alert">{error}</Aviso>}

      {cargando ? (
        <Cargando mensaje="Cargando su QR y sus apoyos" />
      ) : (
        <>
          {fallos.pendientes && (
            <Aviso titulo="No pudimos revisar si tiene entregas por confirmar." tono="alarma" rol="alert">
              <Boton variante="secundario" className="mt-2" onClick={cargar}>Reintentar</Boton>
            </Aviso>
          )}
          {pendientes.length > 0 && (
            <section aria-labelledby="titulo-pendientes" className="mb-10 border-t-2 border-cielo pt-3">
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
                    <div className="flex flex-wrap gap-2">
                      <Boton onClick={() => aceptarEntrega(p.id)} enviando={enviando}>
                        {enviando ? "Guardando" : "Sí, la recibí"}
                      </Boton>
                      {p.estado === "reportada" ? (
                      <Boton
                        variante="secundario"
                        aria-expanded={reporteAbierto === p.id}
                        onClick={() => {
                          setMotivoObs("no_recibi");
                          setReporteAbierto(reporteAbierto === p.id ? null : p.id);
                        }}
                      >
                        No la recibí
                      </Boton>
                      ) : (
                        <p className="m-0 w-full text-sm text-secundario">Si no la recibió, dígaselo al entregador: él la deja en revisión.</p>
                      )}
                    </div>
                    {reporteAbierto === p.id && (
                      <form onSubmit={(e) => enviarObservacion(e, p.id)} className="grid w-full gap-4 bg-hundido p-3">
                        <Campo etiqueta="Cuéntenos qué pasó" ayuda="La entrega queda en revisión; la revisará una persona de la entidad.">
                          {(c) => <Entrada {...c} required maxLength={280} value={notaObs} onChange={(e) => setNotaObs(e.target.value)} />}
                        </Campo>
                        <div>
                          <Boton type="submit" variante="alarma" enviando={enviando}>
                            {enviando ? "Guardando" : "Enviar: no la recibí"}
                          </Boton>
                        </div>
                      </form>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section aria-labelledby="titulo-qr" className="mb-10">
            <h2 id="titulo-qr" className="mt-0 text-lg">Mi código QR</h2>
            {fallos.qr && !qr ? (
              <ErrorDeCarga error={fallos.qr} alReintentar={cargar} />
            ) : qr?.estado === "vigente" && qr?.codigo ? (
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
                {error && <Aviso titulo="No se pudo revocar" tono="alarma" rol="alert">{error}</Aviso>}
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
            {fallos.apoyos && apoyos.length === 0 ? (
              <ErrorDeCarga error={fallos.apoyos} alReintentar={cargar} />
            ) : apoyos.length === 0 ? (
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
                          <EtiquetaEstado className="mt-1" estado={a.estado} />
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
          {consultadoEn && <Procedencia>Datos ficticios. Consultado el {formatearFechaHora(consultadoEn)} (hora de Bogotá).</Procedencia>}
        </>
      )}
    </div>
  );
}
