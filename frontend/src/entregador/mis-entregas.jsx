// Área del entregador (web móvil): entregas asignadas (#18), avance, escaneo QR y confirmación (#19).
import { useCallback, useEffect, useRef, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Estado } from "../comun/ui/estado.jsx";

function claveIdem() {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export default function MisEntregas() {
  const [entregas, setEntregas] = useState([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [enviando, setEnviando] = useState(false);

  // Flujo de escaneo y confirmación (#19)
  const [activa, setActiva] = useState(null);
  const [codigoQr, setCodigoQr] = useState("");
  const [vistaQr, setVistaQr] = useState(null);
  const [camaraActiva, setCamaraActiva] = useState(false);
  const [modoAlternativo, setModoAlternativo] = useState(false);
  const [motivoAlt, setMotivoAlt] = useState("sin_qr");
  const [notaAlt, setNotaAlt] = useState("");
  const videoRef = useRef(null);
  const streamRef = useRef(null);

  const detenerCamara = useCallback(() => {
    setCamaraActiva(false);
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
  }, []);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const r = await obtener("/api/entregas/mis-entregas");
      setEntregas(r?.datos ?? []);
    } catch (e) {
      setError(e.message || "No se pudieron cargar sus entregas.");
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargar();
    return () => detenerCamara();
  }, [cargar, detenerCamara]);

  async function cambiarEstado(id, estado) {
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      await enviar(`/api/entregas/entregas/${id}/estado`, {
        cuerpo: { estado },
        cabeceras: { "Idempotency-Key": claveIdem() },
      });
      setAviso(`Entrega actualizada a "${estado}".`);
      await cargar();
    } catch (e) {
      setError(e.message);
    } finally {
      setEnviando(false);
    }
  }

  async function validarQr(id, codigo) {
    const limpio = (codigo || "").trim().toUpperCase();
    if (!limpio) return;
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      const vista = await enviar(`/api/entregas/entregas/${id}/escaneo`, {
        cuerpo: { codigo_qr: limpio },
      });
      setCodigoQr(limpio);
      setVistaQr(vista);
      detenerCamara();
    } catch (e) {
      setError(e.message || "No se pudo validar el QR.");
    } finally {
      setEnviando(false);
    }
  }

  async function abrirCamara(entregaId) {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia || typeof window.BarcodeDetector === "undefined") {
      setError("No se pudo abrir la cámara. Use el procedimiento alternativo.");
      setModoAlternativo(true);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
      streamRef.current = stream;
      setCamaraActiva(true);
      const detector = new window.BarcodeDetector({ formats: ["qr_code"] });
      setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          videoRef.current.play().catch(() => {});
        }
      }, 50);
      const intentarLeer = async () => {
        if (!streamRef.current || !videoRef.current) return;
        try {
          const codigos = await detector.detect(videoRef.current);
          if (codigos.length > 0 && codigos[0].rawValue) {
            await validarQr(entregaId, codigos[0].rawValue);
            return;
          }
        } catch {
          /* siguiente cuadro */
        }
        if (streamRef.current) requestAnimationFrame(intentarLeer);
      };
      requestAnimationFrame(intentarLeer);
    } catch {
      setError("No se pudo abrir la cámara. Use el procedimiento alternativo.");
      setModoAlternativo(true);
    }
  }

  async function confirmarEntrega(aceptacion) {
    if (!activa) return;
    setEnviando(true);
    setError(null);
    try {
      await enviar(`/api/entregas/entregas/${activa.id}/confirmacion`, {
        cuerpo: { codigo_qr: codigoQr, aceptacion_beneficiario: aceptacion },
        cabeceras: { "Idempotency-Key": claveIdem() },
      });
      setAviso(
        aceptacion
          ? "Entrega confirmada por el beneficiario."
          : "Entrega registrada como observada para revisión humana.",
      );
      setActiva(null);
      setVistaQr(null);
      setCodigoQr("");
      await cargar();
    } catch (e) {
      setError(e.message || "No se pudo completar. Intente de nuevo.");
    } finally {
      setEnviando(false);
    }
  }

  async function enviarAlternativa(e) {
    e.preventDefault();
    if (!activa || !notaAlt.trim()) return;
    setEnviando(true);
    setError(null);
    try {
      await enviar(`/api/entregas/entregas/${activa.id}/confirmacion-alternativa`, {
        cuerpo: { motivo: motivoAlt, nota: notaAlt.trim() },
        cabeceras: { "Idempotency-Key": claveIdem() },
      });
      setAviso("Entrega registrada con procedimiento alternativo (queda en revisión).");
      setActiva(null);
      setModoAlternativo(false);
      setNotaAlt("");
      await cargar();
    } catch (e2) {
      setError(e2.message);
    } finally {
      setEnviando(false);
    }
  }

  async function reportarPosicion() {
    if (!navigator.geolocation) {
      setError("Este navegador no permite compartir ubicación.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          await enviar("/api/entregas/posicion", {
            cuerpo: { lat: pos.coords.latitude, lon: pos.coords.longitude },
          });
          setAviso("Ubicación de jornada actualizada.");
        } catch (err) {
          setError(err.message);
        }
      },
      () => setError("No se obtuvo permiso de ubicación."),
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-tinta">Mis entregas</h1>
          <p className="text-sm text-secundario">Solo ve las entregas asignadas a su cuenta.</p>
        </div>
        <div className="flex gap-2">
          <Boton variante="secundario" onClick={reportarPosicion}>
            Reportar ubicación
          </Boton>
          <Boton variante="secundario" onClick={cargar} disabled={cargando}>
            Actualizar
          </Boton>
        </div>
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

      {activa && (
        <section className="space-y-4 rounded-xl border-2 border-marca bg-panel p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-lg font-semibold text-tinta">Confirmar entrega: {activa.negocio}</h2>
            <Boton
              variante="texto"
              onClick={() => {
                detenerCamara();
                setActiva(null);
                setVistaQr(null);
                setModoAlternativo(false);
                setCodigoQr("");
              }}
            >
              Cerrar
            </Boton>
          </div>

          {!vistaQr && !modoAlternativo && (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-2">
                <Boton onClick={() => abrirCamara(activa.id)}>Escanear QR con cámara</Boton>
                <Boton variante="secundario" onClick={() => setModoAlternativo(true)}>
                  Procedimiento alternativo (sin QR)
                </Boton>
              </div>
              {camaraActiva && (
                <video ref={videoRef} playsInline muted className="w-full max-w-sm rounded-lg border border-regla" />
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  validarQr(activa.id, codigoQr);
                }}
                className="flex flex-wrap gap-2"
              >
                <input
                  type="text"
                  value={codigoQr}
                  onChange={(e) => setCodigoQr(e.target.value)}
                  placeholder="Código QR de 26 caracteres"
                  className="flex-1 rounded-md border border-control bg-fondo px-3 py-2 font-mono text-sm text-tinta"
                />
                <Boton type="submit" variante="secundario" enviando={enviando}>
                  Validar QR
                </Boton>
              </form>
            </div>
          )}

          {vistaQr && (
            <div className="space-y-3 rounded-lg border border-regla bg-fondo p-4">
              <p className="text-sm font-semibold text-tinta">QR válido. Muestre al beneficiario presente:</p>
              <dl className="grid gap-1 text-sm">
                <div><strong>Negocio:</strong> {vistaQr.negocio}</div>
                <div><strong>Apoyo:</strong> {vistaQr.apoyo}</div>
                <div><strong>Entidad:</strong> {vistaQr.entidad}</div>
              </dl>
              <p className="text-xs text-secundario">
                El beneficiario puede aceptar aquí o desde "Mis apoyos" en su propio celular durante los próximos 10 minutos.
              </p>
              <div className="flex flex-wrap gap-2">
                <Boton onClick={() => confirmarEntrega(true)} enviando={enviando}>
                  Beneficiario acepta confirmación
                </Boton>
                <Boton variante="alarma" onClick={() => confirmarEntrega(false)} enviando={enviando}>
                  Beneficiario no acepta (observar)
                </Boton>
              </div>
            </div>
          )}

          {modoAlternativo && (
            <form onSubmit={enviarAlternativa} className="space-y-3 rounded-lg border border-regla bg-fondo p-4">
              <p className="text-sm font-semibold text-tinta">Procedimiento alternativo sin QR (queda en revisión)</p>
              <select
                value={motivoAlt}
                onChange={(e) => setMotivoAlt(e.target.value)}
                className="w-full rounded-md border border-control bg-panel px-3 py-2 text-sm text-tinta"
              >
                <option value="sin_telefono">Sin teléfono</option>
                <option value="sin_qr">Sin QR</option>
                <option value="qr_ilegible">QR ilegible</option>
              </select>
              <input
                type="text"
                required
                maxLength={280}
                value={notaAlt}
                onChange={(e) => setNotaAlt(e.target.value)}
                placeholder="Nota breve para revisión de la entidad"
                className="w-full rounded-md border border-control bg-panel px-3 py-2 text-sm text-tinta"
              />
              <Boton type="submit" variante="alarma" enviando={enviando}>
                Registrar como observada
              </Boton>
            </form>
          )}
        </section>
      )}

      {cargando ? (
        <Estado tipo="cargando" mensaje="Cargando entregas asignadas..." />
      ) : entregas.length === 0 ? (
        <Estado tipo="vacio" mensaje="Aquí aparecerán las entregas que le asignen en una jornada." />
      ) : (
        <div className="space-y-3">
          {entregas.map((item) => (
            <article key={item.id} className="rounded-xl border border-regla bg-panel p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="font-semibold text-tinta">{item.negocio}</p>
                  <p className="text-sm text-secundario">
                    {item.apoyo} · Jornada: {item.jornada} ({item.fecha})
                  </p>
                  <p className="mt-1 text-xs font-medium text-tinta">
                    Estado: {item.estado} · Situación: {item.situacion}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  {item.estado === "asignada" && (
                    <Boton onClick={() => cambiarEstado(item.id, "en_camino")} enviando={enviando}>
                      Iniciar ruta
                    </Boton>
                  )}
                  {item.estado === "en_camino" && (
                    <Boton variante="secundario" onClick={() => cambiarEstado(item.id, "reportada")} enviando={enviando}>
                      Reportar entrega
                    </Boton>
                  )}
                  {(item.estado === "en_camino" || item.estado === "reportada") && (
                    <Boton
                      onClick={() => {
                        setActiva(item);
                        setVistaQr(null);
                        setModoAlternativo(false);
                        setCodigoQr("");
                      }}
                    >
                      Escanear QR / Confirmar
                    </Boton>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
