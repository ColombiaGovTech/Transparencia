// Oferta de la entidad (ADR 0024, T8 y T13): la entidad publica su oferta con contacto institucional
// y enlace oficial, y la ve en el catálogo público. El contenido no se edita: se publica, se cierra
// o se anula con motivo, y para corregir se crea otra. El veedor (consulta) solo lee: la API lo
// impide igual, la pantalla no le ofrece los botones.
import { useCallback, useEffect, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { sesionActual } from "../comun/sesion.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { cn } from "../comun/ui/cn.js";
import { Aviso, Cargando, ErrorDeCarga, Vacio } from "../comun/ui/estado.jsx";
import { formatearFecha } from "../comun/formato.js";
import { CANALES, CANALES_CONTACTO, FORMALIDAD, textoDeContacto } from "../oferta/comun.jsx";
import { QUE_OPERAN } from "./roles.js";
import { Encabezado } from "./encabezado.jsx";

const VACIA = {
  nombre: "", descripcion: "", foco: "", monto_texto: "", requisitos: "", formalidad_minima: "sin_registro",
  requiere_rud: "no", vinculo_sismo: "si", alcance: [], sectores: [], canal_acceso: "presencial", url_fuente: "",
  contacto_canal: "correo", contacto_valor: "", contacto_horario: "", fecha_cierre: "",
};

const AYUDA_CONTACTO = {
  correo: "Un correo de la entidad, por ejemplo atencion@entidad.gov.co. Nunca el de una persona.",
  telefono: "Una línea fija con indicativo (601 a 608) o 01 8000. No se acepta un celular personal.",
  whatsapp: "El WhatsApp institucional de la entidad, con sus 10 dígitos.",
  web: "La página o el formulario donde se atiende, con https://.",
  presencial: "La dirección del punto de atención.",
};

const ETIQUETA_ESTADO = { borrador: "Borrador", publicada: "Publicada", cerrada: "Cerrada" };

const claseTexto =
  "min-h-24 w-full rounded-campo border border-control bg-panel px-3 py-2 text-base text-tinta aria-[invalid=true]:border-alarma";

function Casillas({ leyenda, ayuda, opciones, elegidas, alCambiar }) {
  const alternar = (clave) => alCambiar(elegidas.includes(clave) ? elegidas.filter((c) => c !== clave) : [...elegidas, clave]);
  return (
    <fieldset className="m-0 grid max-w-formulario gap-2 border-0 p-0">
      <legend className="mb-2 p-0 text-sm font-semibold">{leyenda}</legend>
      {ayuda && <p className="m-0 text-xs text-secundario">{ayuda}</p>}
      <div className="flex flex-wrap gap-x-5 gap-y-2">
        {Object.entries(opciones).map(([clave, etiqueta]) => (
          <label key={clave} className="flex min-h-11 items-center gap-2 text-sm">
            <input type="checkbox" className="size-4" checked={elegidas.includes(clave)} onChange={() => alternar(clave)} />
            {etiqueta}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Estado({ oferta }) {
  if (oferta.anulado_en) {
    return <span className="inline-flex rounded-chip border border-alarma bg-alarma-fondo px-2 py-0.5 text-xs font-semibold text-alarma">Anulada</span>;
  }
  const publicada = oferta.estado === "publicada";
  return (
    <span className={cn("inline-flex rounded-chip border px-2 py-0.5 text-xs font-semibold",
      publicada ? "border-cielo-tinta bg-cielo-fondo text-cielo-tinta" : "border-control bg-panel text-tinta")}>
      {ETIQUETA_ESTADO[oferta.estado] ?? oferta.estado}
    </span>
  );
}

function Formulario({ opciones, alCrear }) {
  const [datos, setDatos] = useState(VACIA);
  const [enviando, setEnviando] = useState(null);
  const [error, setError] = useState(null);
  const poner = (campo) => (e) => setDatos((d) => ({ ...d, [campo]: e.target.value }));

  async function guardar(publicar) {
    setError(null);
    if (!datos.alcance.length || !datos.sectores.length) {
      setError("Escoja al menos un lugar donde aplica y un sector.");
      return;
    }
    setEnviando(publicar ? "publicar" : "borrador");
    try {
      const cuerpo = { ...datos, publicar, fecha_cierre: datos.fecha_cierre || null };
      const creada = await enviar("/api/oferta/propias", { cuerpo });
      setDatos(VACIA);
      alCrear(creada, publicar);
    } catch (e) {
      setError(e.message);
    } finally {
      setEnviando(null);
    }
  }

  return (
    <form
      className="grid gap-5 pb-6 pt-2"
      onSubmit={(e) => {
        e.preventDefault();
        guardar(true);
      }}
    >
      <h2 className="m-0 text-lg">Qué ofrece</h2>
      <Campo etiqueta="Nombre de la oferta">
        {(c) => <Entrada {...c} required minLength={3} maxLength={200} value={datos.nombre} onChange={poner("nombre")} />}
      </Campo>
      <Campo etiqueta="Descripción" ayuda="En lenguaje sencillo: qué recibe el negocio y para qué le sirve.">
        {(c) => <textarea {...c} className={claseTexto} maxLength={2000} value={datos.descripcion} onChange={poner("descripcion")} />}
      </Campo>
      <div className="grid max-w-formulario gap-4 md:grid-cols-2">
        <Campo etiqueta="Tipo de apoyo">
          {(c) => (
            <Seleccion {...c} required value={datos.foco} onChange={poner("foco")}>
              <option value="">Escoja</option>
              {Object.entries(opciones.focos).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Monto o condiciones">
          {(c) => <Entrada {...c} maxLength={500} value={datos.monto_texto} onChange={poner("monto_texto")} />}
        </Campo>
      </div>

      <h2 className="m-0 mt-2 text-lg">A quién va</h2>
      <Casillas leyenda="Dónde aplica" opciones={opciones.alcances} elegidas={datos.alcance}
        alCambiar={(v) => setDatos((d) => ({ ...d, alcance: v }))} />
      <Casillas leyenda="Sectores" opciones={opciones.sectores} elegidas={datos.sectores}
        alCambiar={(v) => setDatos((d) => ({ ...d, sectores: v }))} />
      <div className="grid max-w-formulario gap-4 md:grid-cols-3">
        <Campo etiqueta="Registro que pide">
          {(c) => (
            <Seleccion {...c} value={datos.formalidad_minima} onChange={poner("formalidad_minima")}>
              {opciones.formalidades.map((k) => <option key={k} value={k}>{FORMALIDAD[k] ?? k}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Certificado del sismo">
          {(c) => (
            <Seleccion {...c} value={datos.requiere_rud} onChange={poner("requiere_rud")}>
              <option value="no">No lo pide</option>
              <option value="si">Lo pide</option>
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Es por el sismo">
          {(c) => (
            <Seleccion {...c} value={datos.vinculo_sismo} onChange={poner("vinculo_sismo")}>
              <option value="si">Sí</option>
              <option value="no">No</option>
            </Seleccion>
          )}
        </Campo>
      </div>
      <Campo etiqueta="Requisitos">
        {(c) => <textarea {...c} className={claseTexto} maxLength={2000} value={datos.requisitos} onChange={poner("requisitos")} />}
      </Campo>

      <h2 className="m-0 mt-2 text-lg">Cómo se accede y a quién contactar</h2>
      <div className="grid max-w-formulario gap-4 md:grid-cols-2">
        <Campo etiqueta="Cómo se accede">
          {(c) => (
            <Seleccion {...c} value={datos.canal_acceso} onChange={poner("canal_acceso")}>
              {Object.entries(opciones.canales_acceso).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Cierra el" ayuda="Opcional. Después de esta fecha se muestra cerrada.">
          {(c) => <Entrada {...c} type="date" value={datos.fecha_cierre} onChange={poner("fecha_cierre")} />}
        </Campo>
      </div>
      <Campo etiqueta="Enlace oficial" ayuda="La página de la entidad donde está la oferta o sus condiciones.">
        {(c) => <Entrada {...c} type="url" required placeholder="https://" value={datos.url_fuente} onChange={poner("url_fuente")} />}
      </Campo>
      <div className="grid max-w-formulario gap-4 md:grid-cols-2">
        <Campo etiqueta="Canal de contacto">
          {(c) => (
            <Seleccion {...c} value={datos.contacto_canal} onChange={poner("contacto_canal")}>
              {Object.entries(opciones.canales_contacto).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Contacto" ayuda={AYUDA_CONTACTO[datos.contacto_canal]}>
          {(c) => <Entrada {...c} required maxLength={300} value={datos.contacto_valor} onChange={poner("contacto_valor")} />}
        </Campo>
      </div>
      <Campo etiqueta="Horario de atención" ayuda="Opcional. Por ejemplo: lunes a viernes de 8:00 a 17:00.">
        {(c) => <Entrada {...c} maxLength={200} value={datos.contacto_horario} onChange={poner("contacto_horario")} />}
      </Campo>

      {error && <Aviso titulo="No se pudo guardar la oferta" tono="alarma" rol="alert">{error}</Aviso>}
      <p className="m-0 max-w-formulario text-xs text-secundario">
        Al publicarla, cualquiera la ve en la oferta institucional con el nombre de su organización. No se edita después:
        si algo cambia, se anula con motivo y se publica otra.
      </p>
      <div className="flex flex-wrap gap-3">
        <Boton type="submit" enviando={enviando === "publicar"} disabled={enviando !== null}>
          {enviando === "publicar" ? "Publicando" : "Publicar"}
        </Boton>
        <Boton variante="secundario" enviando={enviando === "borrador"} disabled={enviando !== null} onClick={() => guardar(false)}>
          {enviando === "borrador" ? "Guardando" : "Guardar borrador"}
        </Boton>
      </div>
    </form>
  );
}

function Fila({ oferta, puedeOperar, alCambiar }) {
  const [enviando, setEnviando] = useState(false);
  const [anulando, setAnulando] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [error, setError] = useState(null);

  async function accion(ruta, cuerpo, mensaje) {
    setEnviando(true);
    setError(null);
    try {
      await enviar(`/api/oferta/propias/${oferta.codigo}/${ruta}`, { cuerpo });
      setAnulando(false);
      setMotivo("");
      alCambiar(mensaje);
    } catch (e) {
      setError(e.message);
    } finally {
      setEnviando(false);
    }
  }

  const vigente = !oferta.anulado_en;
  return (
    <li className={cn("grid gap-2 border-b border-regla py-4", !vigente && "text-secundario")}>
      <div className="flex flex-wrap items-center gap-3">
        <Estado oferta={oferta} />
        <span className={cn("font-semibold", !vigente && "line-through")}>{oferta.nombre}</span>
        <span className="cifras text-xs text-secundario">{oferta.codigo}</span>
      </div>
      <p className="m-0 text-sm">
        {oferta.foco_etiqueta} · {oferta.lugar}
        {oferta.fecha_cierre ? ` · cierra el ${formatearFecha(oferta.fecha_cierre)}` : ""}
      </p>
      <p className="m-0 text-sm">
        Contacto: {textoDeContacto(oferta)}
        {oferta.contacto_horario ? ` · ${oferta.contacto_horario}` : ""}
      </p>
      {oferta.anulado_en && <p className="m-0 text-sm">Anulada el {formatearFecha(oferta.anulado_en)}: {oferta.anulado_motivo}</p>}
      {error && <Aviso titulo="No se pudo completar la acción" tono="alarma" rol="alert">{error}</Aviso>}
      {puedeOperar && vigente && (
        <div className="flex flex-wrap items-center gap-3">
          {oferta.estado_guardado === "borrador" && (
            <Boton enviando={enviando} onClick={() => accion("publicar", undefined, "Oferta publicada. Ya aparece en la oferta institucional.")}>
              Publicar
            </Boton>
          )}
          {oferta.estado_guardado !== "cerrada" && (
            <Boton variante="secundario" enviando={enviando} onClick={() => accion("cerrar", undefined, "Oferta cerrada. Sigue visible como cerrada.")}>
              Cerrar
            </Boton>
          )}
          {!anulando && (
            <Boton variante="texto" onClick={() => setAnulando(true)}>
              Anular
            </Boton>
          )}
        </div>
      )}
      {anulando && (
        <form
          className="grid max-w-formulario gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            accion("anular", { motivo: motivo.trim() }, "Oferta anulada con motivo. Queda en el registro.");
          }}
        >
          <Campo etiqueta="Motivo de la anulación" ayuda="Queda en el registro con su nombre y la fecha.">
            {(c) => <Entrada {...c} required minLength={3} maxLength={500} value={motivo} onChange={(e) => setMotivo(e.target.value)} />}
          </Campo>
          <div className="flex gap-3">
            <Boton type="submit" variante="alarma" enviando={enviando}>Anular oferta</Boton>
            <Boton variante="texto" onClick={() => setAnulando(false)}>Cancelar</Boton>
          </div>
        </form>
      )}
    </li>
  );
}

export default function OfertaDeLaEntidad() {
  const puedeOperar = QUE_OPERAN.includes(sesionActual()?.rol);
  const [opciones, setOpciones] = useState(null);
  const [ofertas, setOfertas] = useState(null);
  const [error, setError] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [abierto, setAbierto] = useState(false);

  const cargar = useCallback(async () => {
    setError(null);
    try {
      const p = await obtener("/api/oferta/propias");
      setOpciones(p?.opciones ?? null);
      setOfertas(p?.datos ?? []);
    } catch (e) {
      setError(e);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  const vigentes = (ofertas ?? []).filter((o) => !o.anulado_en);
  const anuladas = (ofertas ?? []).filter((o) => o.anulado_en);

  return (
    <div>
      <Encabezado titulo="Oferta de la entidad">
        Publique la oferta de apoyo de su organización con un contacto institucional y su enlace oficial. Aparece en la oferta
        institucional, donde la ven los negocios afectados.
      </Encabezado>

      {aviso && (
        <Aviso titulo={aviso}>
          <a href="#/oferta/catalogo" className="text-tinta">Ver la oferta institucional</a>
        </Aviso>
      )}

      {puedeOperar && opciones && (
        <details className="mb-8 border-y border-regla" open={abierto} onToggle={(e) => setAbierto(e.currentTarget.open)}>
          <summary className="flex min-h-11 cursor-pointer items-center py-2 text-base font-semibold">Nueva oferta</summary>
          <Formulario
            opciones={opciones}
            alCrear={(creada, publicada) => {
              setAbierto(false);
              setAviso(publicada ? `"${creada.nombre}" quedó publicada.` : `"${creada.nombre}" quedó como borrador. Publíquela cuando esté lista.`);
              cargar();
            }}
          />
        </details>
      )}

      {error ? (
        <ErrorDeCarga error={error} alReintentar={cargar} />
      ) : ofertas === null ? (
        <Cargando mensaje="Cargando la oferta de su organización" />
      ) : ofertas.length === 0 ? (
        <Vacio>Su organización todavía no ha publicado oferta.</Vacio>
      ) : (
        <section aria-labelledby="titulo-ofertas">
          <h2 id="titulo-ofertas" className="mt-0 text-lg">
            Ofertas de su organización <span className="cifras font-normal text-secundario">({vigentes.length})</span>
          </h2>
          <ul className="m-0 list-none border-t border-tinta p-0">
            {vigentes.map((o) => (
              <Fila key={o.codigo} oferta={o} puedeOperar={puedeOperar} alCambiar={(m) => { setAviso(m); cargar(); }} />
            ))}
          </ul>
          {anuladas.length > 0 && (
            <details className="mt-6">
              <summary className="min-h-11 cursor-pointer py-2 text-sm font-semibold">
                Anuladas <span className="cifras font-normal text-secundario">({anuladas.length})</span>
              </summary>
              <ul className="m-0 list-none p-0">
                {anuladas.map((o) => <Fila key={o.codigo} oferta={o} puedeOperar={false} alCambiar={() => {}} />)}
              </ul>
            </details>
          )}
        </section>
      )}
    </div>
  );
}
