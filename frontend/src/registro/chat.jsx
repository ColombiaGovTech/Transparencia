// Chat de registro del comerciante (issue #23): escribe o envía una nota de voz, el sistema
// propone los datos, pregunta lo que falta, muestra el resumen y la persona confirma. Antes de
// procesar nada se muestra el aviso previo (CA-8). Documento y clave se escriben en su propio
// campo, nunca en el chat (CA-12). Si el chat no se puede usar, el formulario web sin
// JavaScript cubre el registro.
import { useEffect, useRef, useState } from "react";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { Cargando, ErrorDeCarga, Procedencia } from "../comun/ui/estado.jsx";
import { cn } from "../comun/ui/cn.js";
import { Foto } from "../comun/ui/foto.jsx";
import { FOTOS } from "../comun/fotos.js";
import * as api from "./cliente.js";
import { usarGrabadora } from "./grabadora.js";

function Mensajes({ mensajes }) {
  return (
    <div role="log" aria-live="polite" aria-label="Conversación" className="grid gap-3">
      {mensajes.map((m, i) => (
        <div key={`${m.en}-${i}`} className={cn("max-w-[42rem] border-t py-2", m.de === "traza" ? "border-tinta" : "ml-auto border-marca text-right")}>
          <p className="m-0 mb-1 text-xs font-semibold uppercase tracking-[0.12em] text-secundario">{m.de === "traza" ? "TRAZA" : "Usted"}</p>
          <p className="m-0 whitespace-pre-line">{m.texto}</p>
        </div>
      ))}
    </div>
  );
}

function Opciones({ pregunta, alEscoger, deshabilitado }) {
  if (!pregunta?.opciones?.length || pregunta.tipo !== "texto") return null;
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label={`Opciones para ${pregunta.etiqueta.toLowerCase()}`}>
      {pregunta.opciones.map((o) => (
        <Boton key={o.codigo} variante="secundario" disabled={deshabilitado} onClick={() => alEscoger(o.etiqueta)}>
          {o.etiqueta}
        </Boton>
      ))}
    </div>
  );
}

function Resumen({ estado, ocupado, alCorregir, alDocumento, alConfirmar }) {
  const [editando, setEditando] = useState(null);
  const [valor, setValor] = useState("");
  const [acepta, setAcepta] = useState(false);
  const aviso = estado.aviso_tratamiento;
  return (
    <section aria-labelledby="titulo-resumen" className="mt-6 border-t-2 border-tinta pt-4">
      <h2 id="titulo-resumen" className="mt-0">Su resumen</h2>
      <dl className="m-0">
        {estado.campos.map((c) => (
          <div key={c.campo} className="grid gap-2 border-b border-regla py-2 md:grid-cols-[12rem_1fr_auto] md:items-center">
            <dt className="text-sm text-secundario">{c.etiqueta}</dt>
            <dd className={cn("m-0", c.valor === "sin dato" && "text-secundario")}>
              {editando === c.campo ? (
                <form
                  className="flex flex-wrap gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    alCorregir(c.campo, valor);
                    setEditando(null);
                  }}
                >
                  <label className="sr-only" htmlFor={`corregir-${c.campo}`}>{c.etiqueta}</label>
                  <Entrada id={`corregir-${c.campo}`} className="max-w-sm" autoComplete="off" value={valor} onChange={(e) => setValor(e.target.value)} autoFocus />
                  <Boton type="submit" disabled={ocupado || !valor.trim()}>Guardar cambio</Boton>
                  <Boton variante="texto" onClick={() => setEditando(null)}>Cancelar</Boton>
                </form>
              ) : (
                c.valor
              )}
            </dd>
            {editando !== c.campo && c.campo !== "clave" && (
              <Boton
                variante="texto"
                className="justify-self-start"
                aria-label={`Corregir ${c.etiqueta.toLowerCase()}`}
                onClick={() => {
                  setEditando(c.campo);
                  // El documento se muestra enmascarado: no se precarga para no guardar sus tres últimos dígitos.
                  setValor(c.valor === "sin dato" || c.campo === "numero_documento" ? "" : c.valor);
                }}
              >
                Corregir
              </Boton>
            )}
          </div>
        ))}
      </dl>
      {!estado.campos.some((c) => c.campo === "numero_documento") && (
        <details className="mt-4 border-t border-regla pt-3">
          <summary className="min-h-11 cursor-pointer py-2 font-semibold">Declarar su documento (opcional)</summary>
          <CampoPropio pregunta={{ tipo: "documento", opciones: TIPOS_DOCUMENTO }} ocupado={ocupado} alEnviar={alDocumento} />
        </details>
      )}
      {aviso?.texto && (
        <div className="mt-4">
          <p className="text-sm">{aviso.texto}</p>
          <label className="flex min-h-11 items-center gap-3">
            <input type="checkbox" className="size-5" checked={acepta} onChange={(e) => setAcepta(e.target.checked)} />
            <span>Sí, autorizo el uso de mis datos para gestionar mi apoyo.</span>
          </label>
        </div>
      )}
      <Boton className="mt-3" disabled={!acepta || ocupado} enviando={ocupado} onClick={alConfirmar}>
        {ocupado ? "Guardando…" : "Guardar mi registro"}
      </Boton>
    </section>
  );
}

function formatearSolicitud(numero) {
  const cuerpo = String(numero || "").replace(/^SOL/, "");
  if (cuerpo.length === 10) return `SOL-${cuerpo.slice(0, 5)}-${cuerpo.slice(5)}`;
  if (cuerpo.length === 8) return `SOL-${cuerpo.slice(0, 4)}-${cuerpo.slice(4)}`;
  return String(numero || "");
}

const TIPOS_DOCUMENTO = [
  { codigo: "CC", etiqueta: "Cédula de ciudadanía (CC)" },
  { codigo: "CE", etiqueta: "Cédula de extranjería (CE)" },
  { codigo: "TI", etiqueta: "Tarjeta de identidad (TI)" },
  { codigo: "PA", etiqueta: "Pasaporte (PA)" },
  { codigo: "PPT", etiqueta: "Permiso por Protección Temporal (PPT)" },
];

function CampoPropio({ pregunta, ocupado, alEnviar }) {
  const [valor, setValor] = useState("");
  const [tipo, setTipo] = useState("");
  if (pregunta.tipo === "clave") {
    return (
      <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); alEnviar([[pregunta.campo, valor]]); setValor(""); }}>
        <Campo etiqueta={pregunta.etiqueta} ayuda="Seis dígitos. No se envía a ningún asistente.">
          {(p) => <Entrada {...p} type="password" inputMode="numeric" autoComplete="new-password" maxLength={6} value={valor} onChange={(e) => setValor(e.target.value.replace(/\D/g, ""))} />}
        </Campo>
        <Boton type="submit" className="justify-self-start" disabled={ocupado || valor.length !== 6}>Guardar clave</Boton>
      </form>
    );
  }
  return (
    <form
      className="grid gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        alEnviar([tipo && ["tipo_documento", tipo], valor && ["numero_documento", valor]].filter(Boolean));
        setValor("");
      }}
    >
      <Campo etiqueta="Tipo de documento">
        {(p) => (
          <Seleccion {...p} value={tipo} onChange={(e) => setTipo(e.target.value)}>
            <option value="">Escoja</option>
            {(pregunta.opciones ?? []).map((o) => (
              <option key={o.codigo} value={o.codigo}>{o.etiqueta}</option>
            ))}
          </Seleccion>
        )}
      </Campo>
      <Campo etiqueta="Número de documento" ayuda="Se guarda solo como seudónimo y no se envía a ningún asistente.">
        {(p) => <Entrada {...p} inputMode="numeric" autoComplete="off" value={valor} onChange={(e) => setValor(e.target.value.replace(/[^\dA-Za-z]/g, ""))} />}
      </Campo>
      <Boton type="submit" className="justify-self-start" disabled={ocupado || !valor}>Guardar documento</Boton>
    </form>
  );
}

export default function Chat() {
  const [estado, setEstado] = useState(null);
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const [texto, setTexto] = useState("");
  const [porReintentar, setPorReintentar] = useState(null); // última acción que no llegó al servidor
  const fin = useRef(null);
  const grabadora = usarGrabadora({ alTerminar: (blob) => enviarNota(blob) });

  async function arrancar() {
    setError(null);
    try {
      setEstado(await api.abrir());
    } catch (e) {
      setError(e);
    }
  }
  useEffect(() => {
    arrancar();
  }, []);

  // Si la acción no llegó al servidor, queda para reintentarla igual, con la misma clave de
  // idempotencia: el servidor no la procesa dos veces si sí había llegado.
  async function hacer(accion, { alLograr } = {}) {
    if (ocupado) return;
    setOcupado(true);
    setError(null);
    try {
      setEstado(await accion());
      setPorReintentar(null);
      alLograr?.();
    } catch (e) {
      setError(e);
      setPorReintentar(e.estado === 0 ? { accion, alLograr } : null);
    } finally {
      setOcupado(false);
    }
  }

  useEffect(() => {
    // Sin devolver nada: en Chromium reciente scrollIntoView devuelve una promesa, y React
    // trataría lo devuelto como la función de limpieza del efecto.
    fin.current?.scrollIntoView?.({ block: "end" });
  }, [estado?.mensajes?.length, estado?.fase]);

  const id = estado?.conversacion_id;
  const enviar = (mensaje) => {
    const limpio = mensaje.trim();
    if (!limpio) return;
    const clave = api.nuevaClave();
    return hacer(() => api.enviarTexto(id, limpio, clave), { alLograr: () => setTexto("") });
  };

  function enviarNota(blob) {
    const clave = api.nuevaClave();
    return hacer(() => api.enviarAudio(id, blob, clave));
  }

  async function terminarGrabacion() {
    const blob = await grabadora.detener();
    if (blob) await enviarNota(blob);
  }

  // Varios campos propios (tipo y número de documento) en una sola acción, en orden.
  const guardarCampos = (pares) =>
    hacer(async () => {
      let ultimo = estado;
      for (const [campo, valor] of pares) ultimo = await api.corregir(id, campo, valor);
      return ultimo;
    });

  const noDisponible = error?.estado === 503;

  return (
    <section aria-labelledby="titulo-pagina" className="max-w-3xl">
      <Foto foto={FOTOS.caliGaleriaAlameda} prioridad proporcion="aspect-[16/7] md:aspect-[21/7]" tamanos="(min-width: 48rem) 48rem, 100vw" className="mb-6" />
      <h1 id="titulo-pagina">Registrarse por chat</h1>
      <p className="text-secundario">
        Escriba o envíe una nota de voz. Al final verá un resumen para revisar antes de guardar.
        {" "}
        <a href={api.formularioWeb()}>Prefiero el formulario web</a>.
      </p>

      {!estado && !error && <Cargando mensaje="Abriendo el chat…" />}
      {error && noDisponible && (
        <div role="alert" className="border-t-2 border-alarma bg-alarma-fondo px-4 py-4">
          <p className="m-0 font-semibold text-alarma">{error.message}</p>
          <Boton asChild className="mt-3"><a href={api.formularioWeb()}>Ir al formulario web</a></Boton>
        </div>
      )}
      {error && !noDisponible && (
        error.estado === 0
          ? <ErrorDeCarga error={error} alReintentar={!estado ? arrancar : porReintentar ? () => hacer(porReintentar.accion, { alLograr: porReintentar.alLograr }) : () => setError(null)} />
          : (
            <div role="alert" className="border-t-2 border-alarma bg-alarma-fondo px-3 py-2">
              <p className="m-0 font-semibold text-alarma">{error.message}</p>
              {(error.estado === 404 || !estado) && (
                <Boton className="mt-2" onClick={() => { setEstado(null); arrancar(); }}>
                  {estado ? "Empezar de nuevo" : "Reintentar"}
                </Boton>
              )}
            </div>
          )
      )}

      {estado && (
        <>
          <Mensajes mensajes={estado.mensajes} />

          {estado.fase === "aviso" && (
            <div className="mt-4 flex flex-wrap gap-3">
              <Boton disabled={ocupado} onClick={() => hacer(() => api.responderAviso(id, true))}>Sí, ayúdenme</Boton>
              <Boton variante="secundario" disabled={ocupado} onClick={() => hacer(() => api.responderAviso(id, false))}>
                No, prefiero escribir paso a paso
              </Boton>
            </div>
          )}

          {estado.fase === "recogiendo" && estado.pregunta && ["clave", "documento"].includes(estado.pregunta.tipo) && (
            <div className="mt-4">
              <CampoPropio
                pregunta={estado.pregunta}
                ocupado={ocupado}
                alEnviar={(pares) =>
                  hacer(async () => {
                    let ultimo = estado;
                    for (const [campo, valor] of pares) ultimo = await api.corregir(id, campo, valor);
                    return ultimo;
                  })
                }
              />
            </div>
          )}

          {["recogiendo", "resumen", "tratamiento"].includes(estado.fase) && !["clave", "documento"].includes(estado.pregunta?.tipo) && (
            <div className="mt-4 grid gap-3">
              <Opciones pregunta={estado.pregunta} deshabilitado={ocupado} alEscoger={enviar} />
              <form
                className="flex flex-wrap items-end gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  enviar(texto);
                }}
              >
                <div className="min-w-0 flex-1">
                  <label htmlFor="mensaje-chat" className="text-sm font-semibold">
                    {estado.pregunta ? estado.pregunta.etiqueta : "Su mensaje"}
                  </label>
                  <Entrada id="mensaje-chat" autoComplete="off" maxLength={2000} value={texto} onChange={(e) => setTexto(e.target.value)} disabled={grabadora.grabando} />
                </div>
                <Boton type="submit" disabled={ocupado || !texto.trim() || grabadora.grabando} enviando={ocupado}>
                  {ocupado ? "Enviando…" : "Enviar"}
                </Boton>
                {estado.capacidades?.voz && grabadora.disponible && (
                  grabadora.grabando ? (
                    <Boton variante="alarma" onClick={terminarGrabacion}>
                      Detener y enviar ({grabadora.segundos} s)
                    </Boton>
                  ) : (
                    <Boton variante="secundario" disabled={ocupado || grabadora.iniciando} onClick={grabadora.iniciar}>Grabar nota de voz</Boton>
                  )
                )}
              </form>
              {grabadora.error && <p role="alert" className="m-0 text-sm text-alarma">{grabadora.error}</p>}
            </div>
          )}

          {["resumen", "tratamiento"].includes(estado.fase) && (
            <Resumen
              estado={estado}
              ocupado={ocupado}
              alCorregir={(campo, valor) => hacer(() => api.corregir(id, campo, valor))}
              alDocumento={guardarCampos}
              alConfirmar={() => hacer(() => api.confirmar(id, api.nuevaClave()))}
            />
          )}

          {estado.fase === "confirmado" && (
            <div role="status" className="mt-6 border-t-2 border-tinta pt-4">
              <p className="m-0 font-semibold">Registro guardado.</p>
              {estado.resultado?.numero_solicitud && (
                <p className="m-0 mt-1">
                  Su número de solicitud:{" "}
                  <strong>{formatearSolicitud(estado.resultado.numero_solicitud)}</strong>
                </p>
              )}
              {estado.resultado?.qr_codigo && (
                <p className="m-0 mt-1 break-all text-sm">
                  Su código QR: <code>{estado.resultado.qr_codigo}</code>
                </p>
              )}
              {estado.resultado?.qr_emitido && <p className="m-0 mt-1 text-sm">Su código QR quedó creado.</p>}
              <p className="m-0 mt-2 text-sm">
                <a href="#/registro/seguir">Seguir mi apoyo</a> con este número y su teléfono.
              </p>
            </div>
          )}
          <Procedencia>Datos ficticios. El chat no guarda el audio; el registro solo se crea cuando usted confirma.</Procedencia>
          <div ref={fin} aria-hidden="true" />
        </>
      )}
    </section>
  );
}
