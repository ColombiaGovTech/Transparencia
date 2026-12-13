// Don Dato (ADR 0015): botón fijo abajo a la derecha y panel de conversación por texto y voz.
// Responde según la pantalla; no guarda la conversación; no ejecuta nada por la persona: cuando
// algo se hace en otra pantalla, ofrece un botón para ir. Hablar es opcional y antes de grabar
// dice qué proveedor recibe el audio y que no se conserva.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { usarGrabadora } from "../registro/grabadora.js";
import { Avatar } from "./avatar.jsx";
import { audioDe, bienvenida, preguntar, transcribir } from "./cliente.js";
import { callar, leer, reproducir, textoHablado, vozDisponible } from "./voz.js";
import "./don-dato.css";

const CLAVE_VOZ = "traza-don-dato-voz";
let avisoDeVozAceptado = false; // en memoria, por pestaña: se vuelve a preguntar al recargar

// La voz viene encendida: Don Dato habla salvo que la persona la haya apagado en este equipo.
function leerPreferencia() {
  try {
    return localStorage.getItem(CLAVE_VOZ) !== "0";
  } catch {
    return true;
  }
}
function guardarPreferencia(valor) {
  try {
    localStorage.setItem(CLAVE_VOZ, valor ? "1" : "0");
  } catch {
    /* sin almacenamiento */
  }
}

function Respuesta({ r, alIr }) {
  return (
    <div className="dd-respuesta">
      <p className="dd-titulo">{r.titulo}</p>
      {r.parrafos.map((p, i) => (
        <p key={i}>{p}</p>
      ))}
      {r.entregas?.length > 0 && (
        <ul className="dd-lista" aria-label="Sus entregas">
          {r.entregas.map((e, i) => (
            <li key={i}>
              <span className="dd-lista-titulo">{e.apoyo}</span>
              <span>
                {e.entidad} · {e.fecha}
              </span>
              <span className="dd-estado">{e.estado}</span>
            </li>
          ))}
        </ul>
      )}
      {r.ofertas?.length > 0 && (
        <ul className="dd-lista" aria-label="Ofertas">
          {r.ofertas.map((o) => (
            <li key={o.codigo}>
              <span className="dd-lista-titulo">
                {o.nombre}
                {o.posible && <span className="dd-posible">posible</span>}
              </span>
              <span>
                {o.entidad} · {o.lugar} · {o.foco}
              </span>
              {o.motivos?.length > 0 && <span className="dd-motivos">{o.motivos.join(" · ")}</span>}
              {o.por_confirmar?.length > 0 && <span>Por confirmar: {o.por_confirmar.join(" · ")}</span>}
              {/^https:\/\//.test(o.fuente ?? "") && (
                <a className="dd-enlace" href={o.fuente} target="_blank" rel="noopener noreferrer">
                  Ver la fuente{o.fecha ? `, consultada el ${o.fecha}` : ""}
                </a>
              )}
            </li>
          ))}
        </ul>
      )}
      {r.ir_a && (
        <button type="button" className="dd-ir" onClick={() => alIr(r.ir_a.ruta)}>
          {r.ir_a.etiqueta} →
        </button>
      )}
      <p className="dd-fuente">Fuente: {r.fuente}</p>
    </div>
  );
}

export function DonDato({ pantalla, publico }) {
  const [abierto, setAbierto] = useState(false);
  const [saludo, setSaludo] = useState(null);
  const [mensajes, setMensajes] = useState([]);
  const [texto, setTexto] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState(null);
  const [estado, setEstado] = useState("reposo");
  const [conVoz, setConVoz] = useState(leerPreferencia);
  const [pidiendoAviso, setPidiendoAviso] = useState(false);
  const panel = useRef(null);
  const boton = useRef(null);
  const campo = useRef(null);
  const final = useRef(null);
  const sintesis = vozDisponible();

  // alTerminar solo llega cuando la grabación se detiene sola a los 60 s; al detenerla con el
  // botón, la nota llega por la promesa de detener() (ver registro/grabadora.js).
  const grabadora = usarGrabadora({
    alTerminar: (nota) => {
      setEstado("reposo");
      if (nota) void enviarVoz(nota);
    },
  });
  const detenerGrabadora = useRef(grabadora.detener);
  detenerGrabadora.current = grabadora.detener;

  // Al cambiar de pantalla, Don Dato vuelve a saludar con la ayuda de la nueva. Se conserva el
  // saludo anterior hasta que llegue el nuevo, y una grabación en curso se corta sin enviarse.
  useEffect(() => {
    let vigente = true;
    setMensajes([]);
    setError(null);
    setPidiendoAviso(false);
    bienvenida(pantalla, publico)
      .then((b) => vigente && setSaludo(b))
      .catch(() => vigente && setSaludo({ disponible: false }));
    return () => {
      vigente = false;
      callar();
      void detenerGrabadora.current(); // la nota que devuelve se descarta: no se envía nada
    };
  }, [pantalla, publico]);

  useEffect(() => {
    final.current?.scrollIntoView({ block: "end" });
  }, [mensajes, ocupado]);

  useEffect(() => {
    if (!abierto) return;
    campo.current?.focus();
    const alTeclear = (e) => {
      if (e.key !== "Escape") return;
      if (pidiendoAviso) {
        setPidiendoAviso(false); // primero se cierra el aviso de voz; el panel sigue abierto
        campo.current?.focus();
      } else cerrar();
    };
    document.addEventListener("keydown", alTeclear);
    return () => document.removeEventListener("keydown", alTeclear);
  }, [abierto, pidiendoAviso]);

  if (!saludo?.disponible) return null;

  function cerrar() {
    callar();
    setEstado("reposo");
    setAbierto(false);
    setPidiendoAviso(false);
    boton.current?.focus();
  }

  // Con la voz de Azure activa, Don Dato dice el texto curado del tema (o el saludo) con la voz de
  // Gonzalo; lo que viene de la persona queda escrito. Sin ella, o si falla, lee el navegador.
  async function hablarConAzure(tema) {
    try {
      const blob = await audioDe(pantalla, tema, publico);
      return await reproducir(blob, { alEmpezar: () => setEstado("hablando"), alTerminar: () => setEstado("reposo") });
    } catch {
      return false;
    }
  }

  async function hablar(r) {
    if (!conVoz) return;
    if (saludo.voz_salida && r.tema && (await hablarConAzure(r.tema))) return;
    if (!sintesis) return;
    const leyo = leer(textoHablado(r), {
      privada: r.privada,
      alEmpezar: () => setEstado("hablando"),
      alTerminar: () => setEstado("reposo"),
    });
    if (!leyo && r.privada) setError("Su navegador no tiene una voz que funcione sin enviar el texto afuera. La respuesta sigue escrita.");
  }

  async function enviarPregunta(pregunta) {
    const limpia = pregunta.trim();
    if (!limpia || ocupado) return;
    callar();
    setError(null);
    setTexto("");
    setMensajes((m) => [...m, { de: "persona", texto: limpia }]);
    setOcupado(true);
    try {
      const r = await preguntar(pantalla, limpia, publico);
      setMensajes((m) => [...m, { de: "don-dato", respuesta: r }]);
      void hablar(r);
    } catch (e) {
      setError(e?.message ?? "No pude responder. Intente de nuevo.");
    } finally {
      setOcupado(false);
    }
  }

  async function enviarVoz(nota) {
    setOcupado(true);
    setError(null);
    try {
      const transcrito = await transcribir(nota, publico);
      setOcupado(false);
      await enviarPregunta(transcrito);
    } catch (e) {
      setError(e?.message ?? "No pudimos convertir su voz en texto. Escriba su pregunta.");
      setOcupado(false);
    }
  }

  function tocarMicrofono() {
    if (grabadora.grabando) {
      void grabadora.detener().then((nota) => {
        setEstado("reposo");
        if (nota) void enviarVoz(nota);
      });
      return;
    }
    if (!avisoDeVozAceptado) {
      setPidiendoAviso(true);
      return;
    }
    callar();
    setEstado("escuchando");
    void grabadora.iniciar();
  }

  function aceptarAviso() {
    avisoDeVozAceptado = true;
    setPidiendoAviso(false);
    callar();
    setEstado("escuchando");
    void grabadora.iniciar();
  }

  function cambiarVoz() {
    const nuevo = !conVoz;
    setConVoz(nuevo);
    guardarPreferencia(nuevo);
    if (!nuevo) {
      callar();
      setEstado("reposo");
    }
  }

  function irA(ruta) {
    cerrar();
    window.location.hash = ruta;
  }

  const microfono = saludo.voz_entrada && grabadora.disponible;
  const estadoLeido = grabadora.grabando ? `Escuchando, ${grabadora.segundos} s` : estado === "hablando" ? "Hablando" : ocupado ? "Pensando" : "";

  // Se pinta en <body> con un portal: dentro del contenido, la animación de entrada de cada
  // pantalla (.aparece, con transform) vuelve relativo el position: fixed, y en una página larga
  // como el observatorio el botón quedaba al pie, fuera de la vista.
  return createPortal(
    <>
      {!abierto && (
        <button
          ref={boton}
          type="button"
          className="dd-lanzador"
          onClick={() => {
            setAbierto(true);
            if (conVoz && saludo.voz_salida) void hablarConAzure(null); // saluda en voz alta al abrir
          }}
          aria-haspopup="dialog"
        >
          <Avatar estado="reposo" tamano={48} />
          <span className="dd-lanzador-texto">Pregúntele a Don Dato</span>
        </button>
      )}
      {abierto && (
        <section ref={panel} className="dd-panel" role="dialog" aria-modal="false" aria-labelledby="dd-nombre">
          <header className="dd-cabecera">
            <Avatar estado={grabadora.grabando ? "escuchando" : estado} tamano={48} />
            <div className="dd-cabecera-texto">
              <h2 id="dd-nombre">Don Dato</h2>
              <p>Ayuda de {saludo.nombre_pantalla}</p>
            </div>
            {(sintesis || saludo.voz_salida) && (
              <button type="button" className="dd-icono" onClick={cambiarVoz} aria-pressed={conVoz} title={conVoz ? "Dejar de leer en voz alta" : "Leer las respuestas en voz alta"}>
                {conVoz ? "Voz sí" : "Voz no"}
              </button>
            )}
            <button type="button" className="dd-icono" onClick={cerrar} aria-label="Cerrar Don Dato">
              Cerrar
            </button>
          </header>

          <div className="dd-conversacion" aria-live="polite">
            <div className="dd-respuesta">
              <p>{saludo.saludo}</p>
            </div>
            {mensajes.map((m, i) =>
              m.de === "persona" ? (
                <p key={i} className="dd-persona">
                  {m.texto}
                </p>
              ) : (
                <Respuesta key={i} r={m.respuesta} alIr={irA} />
              ),
            )}
            {ocupado && <p className="dd-pensando">Don Dato está buscando la respuesta…</p>}
            <div className="dd-sugerencias" aria-label="Preguntas sugeridas">
              {(mensajes.at(-1)?.respuesta?.sugerencias ?? saludo.sugerencias).map((s) => (
                <button key={s} type="button" className="dd-sugerencia" onClick={() => enviarPregunta(s)} disabled={ocupado}>
                  {s}
                </button>
              ))}
            </div>
            <div ref={final} />
          </div>

          {pidiendoAviso && (
            <div className="dd-aviso" role="alertdialog" aria-labelledby="dd-aviso-titulo">
              <p id="dd-aviso-titulo" className="dd-titulo">¿Quiere usar su voz?</p>
              <p>{saludo.aviso_voz}</p>
              <p className="dd-ayuda">El navegador le pedirá permiso para el micrófono. Si dice que no, puede escribir su pregunta.</p>
              <div className="dd-aviso-acciones">
                <button type="button" className="dd-primario" onClick={aceptarAviso}>
                  Sí, quiero hablar
                </button>
                <button type="button" className="dd-secundario" onClick={() => { setPidiendoAviso(false); campo.current?.focus(); }}>
                  No, prefiero escribir
                </button>
              </div>
            </div>
          )}

          {error && (
            <p className="dd-error" role="alert">
              {error}
            </p>
          )}
          {grabadora.error && (
            <p className="dd-error" role="alert">
              {grabadora.error}
            </p>
          )}

          <form
            className="dd-entrada"
            onSubmit={(e) => {
              e.preventDefault();
              void enviarPregunta(texto);
            }}
          >
            <label htmlFor="dd-campo" className="dd-oculto">
              Escriba su pregunta
            </label>
            <input
              id="dd-campo"
              ref={campo}
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
              maxLength={500}
              placeholder="Escriba su pregunta"
              autoComplete="off"
              disabled={grabadora.grabando}
            />
            {microfono && (
              <button type="button" className={grabadora.grabando ? "dd-microfono dd-grabando" : "dd-microfono"} onClick={tocarMicrofono} aria-pressed={grabadora.grabando} disabled={ocupado || grabadora.iniciando}>
                {grabadora.grabando ? "Enviar voz" : "Hablar"}
              </button>
            )}
            <button type="submit" className="dd-primario" disabled={ocupado || !texto.trim()}>
              Preguntar
            </button>
          </form>
          <p className="dd-oculto" aria-live="polite">
            {estadoLeido}
          </p>
        </section>
      )}
    </>,
    document.body,
  );
}
