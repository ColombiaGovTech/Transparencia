// Coincidencias (#16): señales de registros ciudadanos con toma auditada, umbrales y revisión humana.
import { useCallback, useEffect, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { sesionActual } from "../comun/sesion.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Estado } from "../comun/ui/estado.jsx";
import { TEXTOS } from "./roles.js";

export default function Coincidencias() {
  const rol = sesionActual()?.rol;
  const puedeOperar = rol === "entidad" || rol === "admin";

  const [senales, setSenales] = useState([]);
  const [umbrales, setUmbrales] = useState(null);
  const [muyAlta, setMuyAlta] = useState("0.85");
  const [media, setMedia] = useState("0.55");
  const [importacionId, setImportacionId] = useState("");
  const [lista, setLista] = useState([]);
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

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-tinta">Coincidencias</h1>
        <p className="text-sm text-secundario">
          Toda vinculación la confirma una persona. Entre entidades solo se muestran señales sin datos personales.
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

      {umbrales && (
        <section className="rounded-xl border border-regla bg-panel p-4">
          <h2 className="font-semibold text-tinta">Umbrales de bandas vigentes</h2>
          {puedeOperar ? (
            <form onSubmit={guardarUmbrales} className="mt-2 flex flex-wrap items-end gap-3">
              <label className="text-sm text-tinta">
                Banda muy alta
                <input
                  type="number"
                  step="0.01"
                  min="0.1"
                  max="1"
                  value={muyAlta}
                  onChange={(e) => setMuyAlta(e.target.value)}
                  className="mt-1 block w-28 rounded-md border border-control bg-fondo px-3 py-1.5 text-sm"
                />
              </label>
              <label className="text-sm text-tinta">
                Banda media
                <input
                  type="number"
                  step="0.01"
                  min="0.05"
                  max="0.99"
                  value={media}
                  onChange={(e) => setMedia(e.target.value)}
                  className="mt-1 block w-28 rounded-md border border-control bg-fondo px-3 py-1.5 text-sm"
                />
              </label>
              <Boton type="submit" variante="secundario" enviando={enviando}>
                Guardar umbrales
              </Boton>
            </form>
          ) : (
            <p className="mt-1 text-sm text-secundario">
              Muy alta: {umbrales.muy_alta} · Media: {umbrales.media}
            </p>
          )}
        </section>
      )}

      <section className="rounded-xl border border-regla bg-panel p-4">
        <h2 className="font-semibold text-tinta">Revisión por importación</h2>
        <form onSubmit={consultarImportacion} className="mt-2 flex flex-wrap gap-2">
          <input
            type="text"
            value={importacionId}
            onChange={(e) => setImportacionId(e.target.value)}
            placeholder="UUID de importación"
            className="flex-1 rounded-md border border-control bg-fondo px-3 py-2 text-sm text-tinta"
          />
          <Boton type="submit" variante="secundario" enviando={enviando}>
            Buscar coincidencias
          </Boton>
        </form>
        {lista.length > 0 && (
          <div className="mt-3 space-y-2">
            {lista.map((c) => (
              <div key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-regla bg-fondo p-3 text-sm">
                <div>
                  <p className="font-medium text-tinta">
                    Banda: {c.banda} · Puntaje: {c.puntaje} · Estado: {c.estado || "pendiente"}
                  </p>
                  <p className="text-xs text-secundario">Motivos: {(c.motivos || []).join(", ") || "sin detalle"}</p>
                </div>
                {puedeOperar && (!c.estado || c.estado === "pendiente") && (
                  <div className="flex gap-2">
                    <Boton onClick={() => resolverCoincidencia(c.id, "confirmada")} enviando={enviando}>
                      Confirmar
                    </Boton>
                    <Boton variante="secundario" onClick={() => resolverCoincidencia(c.id, "rechazada")} enviando={enviando}>
                      Rechazar
                    </Boton>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="rounded-xl border border-regla bg-panel p-4">
        <h2 className="font-semibold text-tinta">Señales de registros ciudadanos</h2>
        {cargando ? (
          <Estado tipo="cargando" mensaje="Cargando señales..." />
        ) : senales.length === 0 ? (
          <Estado tipo="vacio" mensaje={TEXTOS.vacio} />
        ) : (
          <div className="mt-3 space-y-2">
            {senales.map((s) => (
              <div key={s.registro_ciudadano_id} className="rounded-lg border border-regla bg-fondo p-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-medium text-tinta">{s.clase} — {s.senal}</p>
                    <p className="font-mono text-xs text-secundario">{s.registro_ciudadano_id}</p>
                  </div>
                  {puedeOperar && (
                    <Boton
                      variante="secundario"
                      onClick={() => setTomaActiva(tomaActiva === s.registro_ciudadano_id ? null : s.registro_ciudadano_id)}
                    >
                      {tomaActiva === s.registro_ciudadano_id ? "Cancelar" : "Tomar registro"}
                    </Boton>
                  )}
                </div>
                {tomaActiva === s.registro_ciudadano_id && (
                  <form onSubmit={(e) => tomarRegistro(e, s.registro_ciudadano_id)} className="mt-2 flex flex-wrap gap-2">
                    <input
                      type="text"
                      required
                      value={motivoToma}
                      onChange={(e) => setMotivoToma(e.target.value)}
                      placeholder="Motivo auditado para tomar el registro"
                      className="flex-1 rounded-md border border-control bg-panel px-3 py-1.5 text-sm"
                    />
                    <Boton type="submit" enviando={enviando}>Confirmar toma</Boton>
                  </form>
                )}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
