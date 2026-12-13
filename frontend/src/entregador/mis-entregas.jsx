// Área del entregador (web móvil): entregas asignadas (#18), avance, escaneo QR y confirmación (#19).
import { useCallback, useEffect, useRef, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Aviso, Cargando, Vacio } from "../comun/ui/estado.jsx";
import { Encabezado } from "../comun/ui/encabezado.jsx";
import { FOTOS } from "../comun/fotos.js";
import { cn } from "../comun/ui/cn.js";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { EtiquetaEstado } from "../comun/ui/etiqueta-estado.jsx";
import { formatearFecha, formatearFechaHora } from "../comun/formato.js";
import { nombreDeEstado } from "../comun/estados-entrega.js";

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
  const [enviando, setEnviando] = useState(false); // true para el panel; el id para una entrega
  const [errorEntrega, setErrorEntrega] = useState(null);
  const [compartiendo, setCompartiendo] = useState(false);
  const [ultimoEnvio, setUltimoEnvio] = useState(null);

  // Flujo de escaneo y confirmación (#19)
  const [activa, setActiva] = useState(null);
  const [codigoQr, setCodigoQr] = useState("");
  const [vistaQr, setVistaQr] = useState(null);
  const [camaraActiva, setCamaraActiva] = useState(false);
  const [modoAlternativo, setModoAlternativo] = useState(false);
  const [motivoAlt, setMotivoAlt] = useState("sin_qr");
  const [notaAlt, setNotaAlt] = useState("");
  const videoRef = useRef(null);
  const panelConfirmar = useRef(null);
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
    setEnviando(id); // solo esa entrega queda "Guardando"; las demás siguen disponibles
    setError(null);
    setErrorEntrega(null);
    setAviso(null);
    try {
      await enviar(`/api/entregas/entregas/${id}/estado`, {
        cuerpo: { estado },
        cabeceras: { "Idempotency-Key": claveIdem() },
      });
      setAviso(`Entrega actualizada: ${nombreDeEstado(estado)}.`);
      await cargar();
    } catch (e) {
      setErrorEntrega({ id, texto: e.message || "No se pudo actualizar. Intente de nuevo." });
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
      setAviso("Entrega reportada sin QR. Queda en revisión hasta que la persona la confirme con su QR.");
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
      setCompartiendo(false);
      return;
    }
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          await enviar("/api/entregas/posicion", {
            cuerpo: { lat: pos.coords.latitude, lon: pos.coords.longitude },
          });
          setUltimoEnvio(new Date().toISOString());
        } catch (err) {
          setError(err.message);
        }
      },
      () => {
        setError("No se obtuvo permiso de ubicación.");
        setCompartiendo(false);
      },
    );
  }

  // Al abrir la confirmación, el foco va al panel: queda arriba de una lista que puede ser larga.
  useEffect(() => {
    if (activa) panelConfirmar.current?.focus();
  }, [activa?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const enRuta = entregas.some((e) => e.estado === "asignada" || e.estado === "en_camino");
  const siguiente = entregas.find((e) => e.situacion === "sigue");

  // Compartir ubicación: un envío al encender y luego cada minuto, hasta Detener o hasta que no
  // quede ninguna entrega en ruta (lineamientos, "Mapas y gráficos").
  useEffect(() => {
    if (!compartiendo) return undefined;
    if (!enRuta) {
      setCompartiendo(false);
      return undefined;
    }
    reportarPosicion();
    const reloj = setInterval(reportarPosicion, 60000);
    return () => clearInterval(reloj);
  }, [compartiendo, enRuta]); // eslint-disable-line react-hooks/exhaustive-deps

  const PASO = {
    asignada: "Inicie la ruta cuando salga hacia el negocio.",
    en_camino: "Al llegar, escanee el QR del beneficiario.",
    reportada: "Falta que el beneficiario confirme. Puede escanear su QR.",
  };
  const grupos = [
    { clave: "sigue", titulo: "Siguiente entrega" },
    { clave: "pendiente", titulo: "Pendientes" },
    { clave: "entregada", titulo: "Entregadas" },
  ].map((g) => ({ ...g, items: entregas.filter((e) => (e.situacion ?? "pendiente") === g.clave) }));

  const tarjeta = (item, destacada) => (
    <li key={item.id} className={cn("border-b border-regla py-4", destacada && "border-b-0")}>
      <p className="m-0 text-base font-semibold">{item.negocio}</p>
      <p className="m-0 text-sm text-secundario">
        {item.apoyo} · {item.jornada} · {formatearFecha(item.fecha)}
      </p>
      <EtiquetaEstado className="mt-2" estado={item.estado} />
      {PASO[item.estado] && <p className="m-0 mt-2 text-sm">{PASO[item.estado]}</p>}
      {errorEntrega?.id === item.id && (
        <p role="alert" className="m-0 mt-2 border-t border-alarma pt-2 text-sm text-alarma">
          {errorEntrega.texto}
        </p>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        {item.estado === "asignada" && (
          <Boton onClick={() => cambiarEstado(item.id, "en_camino")} enviando={enviando === item.id}>
            Iniciar ruta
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
            Escanear QR
          </Boton>
        )}
        {item.estado === "en_camino" && (
          <Boton variante="secundario" onClick={() => cambiarEstado(item.id, "reportada")} enviando={enviando === item.id}>
            Reportar entregada sin escanear
          </Boton>
        )}
      </div>
    </li>
  );

  return (
    <div>
      <Encabezado
        titulo="Mis entregas"
        foto={FOTOS.manizalesCentro}
        acciones={
          <>
            <Boton variante="secundario" aria-pressed={compartiendo} disabled={!enRuta && !compartiendo} onClick={() => setCompartiendo((c) => !c)}>
              {compartiendo ? "Detener ubicación" : "Compartir ubicación"}
            </Boton>
            <Boton variante="secundario" onClick={cargar} disabled={cargando}>
              Actualizar
            </Boton>
          </>
        }
      >
        Solo ve las entregas asignadas a su cuenta.
        <span className="block">
          {compartiendo
            ? `Compartiendo ubicación cada minuto${ultimoEnvio ? `; último envío ${formatearFechaHora(ultimoEnvio).slice(11)}` : ""}.`
            : enRuta
              ? "La ubicación solo se comparte mientras usted la tenga encendida."
              : "Podrá compartir su ubicación cuando tenga una entrega asignada o en camino."}
        </span>
      </Encabezado>

      {aviso && <Aviso titulo={aviso} />}
      {error && <Aviso titulo="No se pudo completar la acción" tono="alarma" rol="alert">{error}</Aviso>}

      {activa && (
        <section ref={panelConfirmar} tabIndex={-1} aria-labelledby="titulo-confirmar" className="mb-8 border-y-2 border-tinta py-4 outline-none">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p className="m-0 text-xs font-semibold uppercase tracking-[0.15em] text-secundario">Confirmar entrega</p>
              <h2 id="titulo-confirmar" className="mt-1 mb-0 text-lg">{activa.negocio}</h2>
            </div>
            <Boton variante="texto" onClick={() => {
                detenerCamara();
                setActiva(null);
                setVistaQr(null);
                setModoAlternativo(false);
                setCodigoQr("");
              }}>
              Cerrar
            </Boton>
          </div>

          {!vistaQr && !modoAlternativo && (
            <div className="mt-4 grid gap-4">
              <div className="flex flex-wrap gap-2">
                <Boton onClick={() => abrirCamara(activa.id)}>Escanear con la cámara</Boton>
                <Boton variante="secundario" onClick={() => setModoAlternativo(true)}>
                  No tiene teléfono o QR
                </Boton>
              </div>
              {camaraActiva && <video ref={videoRef} playsInline muted className="w-full max-w-sm border border-regla" />}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  validarQr(activa.id, codigoQr);
                }}
                className="flex flex-wrap items-end gap-3"
              >
                <Campo etiqueta="Código del QR" ayuda="Los 26 caracteres bajo el QR, si la cámara no lo lee." className="w-full max-w-[24rem]">
                  {(c) => <Entrada {...c} required value={codigoQr} onChange={(e) => setCodigoQr(e.target.value)} autoComplete="off" spellCheck={false} autoCapitalize="characters" />}
                </Campo>
                <Boton type="submit" variante="secundario" enviando={enviando === true}>
                  Validar código
                </Boton>
              </form>
            </div>
          )}

          {vistaQr && (
            <div className="mt-4 grid gap-3">
              <p className="m-0 font-semibold">QR válido. Muéstrele estos datos a la persona presente:</p>
              <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
                <dt className="text-secundario">Negocio</dt>
                <dd className="m-0">{vistaQr.negocio}</dd>
                <dt className="text-secundario">Apoyo</dt>
                <dd className="m-0">{vistaQr.apoyo}</dd>
                <dt className="text-secundario">Entidad</dt>
                <dd className="m-0">{vistaQr.entidad}</dd>
              </dl>
              <p className="m-0 text-sm text-secundario">También puede aceptar desde Mis apoyos en su propio celular durante los próximos 10 minutos.</p>
              <div className="flex flex-wrap gap-2">
                <Boton onClick={() => confirmarEntrega(true)} enviando={enviando === true}>
                  La persona acepta
                </Boton>
                <Boton variante="alarma" onClick={() => confirmarEntrega(false)} enviando={enviando === true}>
                  No acepta: dejar en revisión
                </Boton>
              </div>
            </div>
          )}

          {modoAlternativo && (
            <form onSubmit={enviarAlternativa} className="mt-4 grid gap-4">
              <p className="m-0 text-sm">Sin QR la entrega queda reportada, en revisión. No cuenta como verificada hasta que la persona la confirme con su QR.</p>
              <Campo etiqueta="Motivo">
                {(c) => (
                  <Seleccion {...c} value={motivoAlt} onChange={(e) => setMotivoAlt(e.target.value)}>
                    <option value="sin_telefono">No tiene teléfono</option>
                    <option value="sin_qr">No tiene el QR</option>
                    <option value="qr_ilegible">El QR no se puede leer</option>
                  </Seleccion>
                )}
              </Campo>
              <Campo etiqueta="Nota para la entidad">
                {(c) => <Entrada {...c} required maxLength={280} value={notaAlt} onChange={(e) => setNotaAlt(e.target.value)} />}
              </Campo>
              <div>
                <Boton type="submit" variante="alarma" enviando={enviando === true}>
                  Registrar como reportada
                </Boton>
              </div>
            </form>
          )}
        </section>
      )}

      {cargando ? (
        <Cargando mensaje="Cargando entregas asignadas" />
      ) : entregas.length === 0 ? (
        <Vacio>Aquí aparecerán las entregas que le asignen en una jornada.</Vacio>
      ) : (
        grupos
          .filter((g) => g.items.length > 0)
          .map((g) => (
            <section key={g.clave} aria-labelledby={`grupo-${g.clave}`} className={cn("mb-8", g.clave === "sigue" && "border-t-2 border-cielo pt-3")}>
              <h2 id={`grupo-${g.clave}`} className="m-0 text-lg">
                {g.titulo} {g.clave !== "sigue" && <span className="cifras font-normal text-secundario">({g.items.length})</span>}
              </h2>
              <ul className={cn("m-0 list-none p-0", g.clave !== "sigue" && "border-t border-regla mt-2")}>{g.items.map((item) => tarjeta(item, g.clave === "sigue"))}</ul>
            </section>
          ))
      )}

      {siguiente && !activa && (siguiente.estado === "asignada" || siguiente.estado === "en_camino" || siguiente.estado === "reportada") && (
        <>
          <div aria-hidden="true" className="h-20 md:hidden" />
          <div className="fixed inset-x-0 bottom-0 z-20 flex items-center gap-3 border-t border-tinta bg-panel px-4 py-3 md:hidden">
            <p className="m-0 min-w-0 flex-1 truncate text-sm">
              <span className="block text-xs text-secundario">Siguiente</span>
              {siguiente.negocio}
            </p>
            {siguiente.estado === "asignada" ? (
              <Boton onClick={() => cambiarEstado(siguiente.id, "en_camino")} enviando={enviando === siguiente.id}>
                Iniciar ruta
              </Boton>
            ) : (
              <Boton onClick={() => { setActiva(siguiente); setVistaQr(null); setModoAlternativo(false); setCodigoQr(""); }}>
                Escanear QR
              </Boton>
            )}
          </div>
        </>
      )}
    </div>
  );
}
