// Coincidencias (#16): señales de registros ciudadanos con toma auditada, umbrales y revisión humana.
import { useCallback, useEffect, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { sesionActual } from "../comun/sesion.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { cn } from "../comun/ui/cn.js";
import { Aviso, Cargando, Vacio } from "../comun/ui/estado.jsx";
import { abreviarCodigo, formatearFechaHora, formatearNumero, SIN_DATO } from "../comun/formato.js";
import { importacionesRecientes } from "./importaciones-recientes.js";
import { TEXTOS } from "./roles.js";
import { Encabezado } from "./encabezado.jsx";
import { motivosLegibles } from "./coincidencias-datos.js";

export default function Coincidencias() {
  const rol = sesionActual()?.rol;
  const puedeOperar = rol === "entidad" || rol === "admin";

  const [senales, setSenales] = useState([]);
  const [umbrales, setUmbrales] = useState(null);
  const [muyAlta, setMuyAlta] = useState("0.85");
  const [media, setMedia] = useState("0.55");
  const [importacionId, setImportacionId] = useState(() => importacionesRecientes()[0]?.id ?? "");
  const [lista, setLista] = useState([]);
  const [buscada, setBuscada] = useState(false);
  const [eleccion, setEleccion] = useState(() => importacionesRecientes()[0]?.id ?? "");
  const [cargando, setCargando] = useState(true);
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [motivoToma, setMotivoToma] = useState("");
  const [tomaActiva, setTomaActiva] = useState(null);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const [s, u] = await Promise.all([
        obtener("/api/conciliacion/senales-registro-ciudadano"),
        obtener("/api/conciliacion/umbrales").catch(() => null),
      ]);
      setSenales(s?.datos ?? []);
      if (u) {
        setUmbrales(u);
        setMuyAlta(String(u.muy_alta ?? 0.85));
        setMedia(String(u.media ?? 0.55));
      }
    } catch (e) {
      setError(e.message || "No se pudieron cargar las coincidencias.");
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  async function consultarImportacion(e) {
    e.preventDefault();
    if (!importacionId.trim()) return;
    setEnviando(true);
    setError(null);
    try {
      const r = await obtener(`/api/conciliacion/importaciones/${importacionId.trim()}/coincidencias`);
      setLista(r?.datos ?? []);
      setBuscada(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function resolverCoincidencia(id, resolucion) {
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      await enviar(`/api/conciliacion/coincidencias/${id}/resolucion`, { cuerpo: { resolucion } });
      setAviso(`Coincidencia marcada como ${resolucion}.`);
      setLista((prev) => prev.map((c) => (c.id === id ? { ...c, estado: resolucion } : c)));
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function guardarUmbrales(e) {
    e.preventDefault();
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      const actualizado = await enviar("/api/conciliacion/umbrales", {
        metodo: "PUT",
        cuerpo: { muy_alta: Number(muyAlta), media: Number(media) },
      });
      setUmbrales(actualizado);
      setAviso("Umbrales de conciliación actualizados.");
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function tomarRegistro(e, beneficiarioId) {
    e.preventDefault();
    if (!motivoToma.trim()) return;
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      await enviar("/api/identidad/tomas", {
        cuerpo: { beneficiario_id: beneficiarioId, motivo: motivoToma.trim() },
      });
      setTomaActiva(null);
      setMotivoToma("");
      setAviso("Registro ciudadano tomado con constancia en auditoría.");
      await cargar();
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  const recientes = importacionesRecientes();
  const OTRA = "__otra__";
  const escribiendo = recientes.length === 0 || eleccion === OTRA;

  return (
    <div>
      <Encabezado titulo="Coincidencias">
        Toda vinculación la confirma una persona. Entre entidades solo se muestran señales sin datos personales.
      </Encabezado>

      {aviso && <Aviso titulo={aviso} />}
      {error && <Aviso titulo="No se pudo completar la acción" tono="alarma" rol="alert">{error}</Aviso>}

      <section aria-labelledby="titulo-revision" className="mb-10">
        <h2 id="titulo-revision" className="mt-0 text-lg">Revisar las coincidencias de una importación</h2>
        <form onSubmit={consultarImportacion} className="flex flex-wrap items-end gap-4">
          {recientes.length > 0 && (
            <Campo etiqueta="Importación" className="w-full max-w-[28rem]">
              {(c) => (
                <Seleccion {...c} value={eleccion} onChange={(e) => { setEleccion(e.target.value); setImportacionId(e.target.value === OTRA ? "" : e.target.value); }}>
                  {recientes.map((r) => (
                    <option key={r.id} value={r.id}>
                      Importación del {formatearFechaHora(r.en)}
                      {r.filas != null ? ` · ${formatearNumero(r.filas)} filas` : ""} · {abreviarCodigo(r.id)}
                    </option>
                  ))}
                  <option value={OTRA}>Otra importación (escribir su código)</option>
                </Seleccion>
              )}
            </Campo>
          )}
          {escribiendo && (
            <Campo etiqueta="Código de la importación" ayuda="Aparece al terminar de guardar un archivo en Importaciones." className="w-full max-w-[28rem]">
              {(c) => <Entrada {...c} required value={importacionId} onChange={(e) => setImportacionId(e.target.value)} autoComplete="off" spellCheck={false} />}
            </Campo>
          )}
          <Boton type="submit" variante="secundario" enviando={enviando}>
            Buscar coincidencias
          </Boton>
        </form>

        {buscada && lista.length === 0 && <Vacio>Esta importación no tiene coincidencias por revisar.</Vacio>}
        {lista.length > 0 && (
          <ul className="m-0 mt-4 list-none border-t border-tinta p-0">
            {lista.map((c) => {
              const pendiente = !c.estado || c.estado === "pendiente";
              return (
                <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-regla py-3">
                  <div className="min-w-0">
                    <p className="m-0 font-semibold">
                      Banda {c.banda ?? SIN_DATO} · puntaje <span className="cifras">{c.puntaje != null ? formatearNumero(c.puntaje, 2) : SIN_DATO}</span>
                    </p>
                    <p className="m-0 text-sm text-secundario">Motivos: {motivosLegibles(c.motivos).join("; ") || "sin detalle"}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-chip border border-control px-2 py-0.5 text-xs font-semibold">{RESOLUCION[c.estado ?? "pendiente"] ?? c.estado}</span>
                    {puedeOperar && pendiente && (
                      <>
                        <Boton onClick={() => resolverCoincidencia(c.id, "confirmada")} enviando={enviando}>
                          Confirmar vínculo
                        </Boton>
                        <Boton variante="secundario" onClick={() => resolverCoincidencia(c.id, "rechazada")} enviando={enviando}>
                          Rechazar
                        </Boton>
                      </>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-labelledby="titulo-senales" className="mb-10">
        <h2 id="titulo-senales" className="mt-0 text-lg">
          Señales de registros ciudadanos {!cargando && <span className="cifras font-normal text-secundario">({senales.length})</span>}
        </h2>
        <p className="m-0 mb-2 text-sm text-secundario">Registros hechos por los propios comerciantes que podrían repetir o completar uno de la entidad.</p>
        {cargando ? (
          <Cargando mensaje="Cargando señales" />
        ) : senales.length === 0 ? (
          <Vacio>{TEXTOS.vacio}</Vacio>
        ) : (
          <ul className="m-0 list-none border-t border-tinta p-0">
            {senales.map((s) => {
              const abierta = tomaActiva === s.registro_ciudadano_id;
              return (
                <li key={s.registro_ciudadano_id} className={cn("border-b border-regla py-3", abierta && "bg-hundido px-3")}>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="m-0 font-semibold">{frase(s)}</p>
                      <p className="cifras m-0 text-sm text-secundario">Registro {abreviarCodigo(s.registro_ciudadano_id)}</p>
                    </div>
                    {puedeOperar && (
                      <Boton variante="secundario" aria-expanded={abierta} onClick={() => setTomaActiva(abierta ? null : s.registro_ciudadano_id)}>
                        {abierta ? "Cerrar" : "Tomar registro"}
                      </Boton>
                    )}
                  </div>
                  {abierta && (
                    <form onSubmit={(e) => tomarRegistro(e, s.registro_ciudadano_id)} className="mt-3 grid gap-3">
                      <Campo etiqueta="Motivo para tomar el registro" ayuda="Queda en la auditoría con su nombre y la hora.">
                        {(c) => <Entrada {...c} required value={motivoToma} onChange={(e) => setMotivoToma(e.target.value)} />}
                      </Campo>
                      <div>
                        <Boton type="submit" enviando={enviando}>
                          Confirmar toma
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

      {umbrales && (
        <section aria-labelledby="titulo-umbrales" className="border-t border-regla pt-4">
          <h2 id="titulo-umbrales" className="mt-0 text-lg">Umbrales de las bandas</h2>
          <p className="m-0 mb-3 text-sm text-secundario">Desde qué puntaje una coincidencia cae en banda muy alta o media. Cambiarlos afecta las revisiones siguientes.</p>
          {puedeOperar ? (
            <form onSubmit={guardarUmbrales} className="flex flex-wrap items-end gap-4">
              <Campo etiqueta="Banda muy alta desde" className="w-44">
                {(c) => <Entrada {...c} type="number" step="0.01" min="0.1" max="1" inputMode="decimal" value={muyAlta} onChange={(e) => setMuyAlta(e.target.value)} />}
              </Campo>
              <Campo etiqueta="Banda media desde" className="w-44">
                {(c) => <Entrada {...c} type="number" step="0.01" min="0.05" max="0.99" inputMode="decimal" value={media} onChange={(e) => setMedia(e.target.value)} />}
              </Campo>
              <Boton type="submit" variante="secundario" enviando={enviando}>
                Guardar umbrales
              </Boton>
            </form>
          ) : (
            <p className="cifras m-0 text-sm">
              Muy alta desde {formatearNumero(umbrales.muy_alta, 2)} · media desde {formatearNumero(umbrales.media, 2)}
            </p>
          )}
        </section>
      )}
    </div>
  );
}

const RESOLUCION = { pendiente: "Por revisar", confirmada: "Vínculo confirmado", rechazada: "Rechazada" };

// "posible duplicado" + "documento" -> "Posible duplicado por documento".
function frase(s) {
  const clase = String(s.clase ?? "señal").trim();
  return `${clase.charAt(0).toUpperCase()}${clase.slice(1)}${s.senal ? ` por ${s.senal}` : ""}`;
}
