// Piezas compartidas del área de oferta: portada por foco, tarjeta y detalle con fuente (ADR 0016).
import { useRef, useState } from "react";
import { Boton, variantesDeBoton } from "../comun/ui/boton.jsx";
import { ContenidoDeDialogo, Dialogo } from "../comun/ui/dialogo.jsx";
import { formatearFecha } from "../comun/formato.js";
import "./oferta.css";

export const CANALES = {
  presencial: "Presencial",
  web: "En línea",
  whatsapp: "WhatsApp",
  intermediario_financiero: "Banco o cooperativa",
};
export const FORMALIDAD = {
  sin_registro: "No exige registro mercantil",
  rut: "Pide RUT",
  registro_mercantil: "Pide matrícula mercantil",
  formal_con_empleados: "Empresa formal con empleados",
};

// Contacto institucional de una oferta publicada por la entidad (ADR 0024).
export const CANALES_CONTACTO = {
  correo: "Correo",
  telefono: "Línea de atención",
  whatsapp: "WhatsApp",
  web: "Sitio de atención",
  presencial: "Punto de atención",
};

const telefonoLegible = (d) =>
  d.startsWith("018000") ? `01 8000 ${d.slice(6, 9)} ${d.slice(9)}` : d.length === 10 ? `${d.slice(0, 3)} ${d.slice(3, 6)} ${d.slice(6)}` : d;

export function textoDeContacto(oferta) {
  const v = oferta.contacto_valor ?? "";
  const legible = oferta.contacto_canal === "telefono" || oferta.contacto_canal === "whatsapp" ? telefonoLegible(v) : v;
  return `${CANALES_CONTACTO[oferta.contacto_canal] ?? "Contacto"}: ${legible}`;
}

function enlaceDeContacto(oferta) {
  const v = oferta.contacto_valor ?? "";
  if (oferta.contacto_canal === "correo") return `mailto:${v}`;
  if (oferta.contacto_canal === "telefono") return `tel:+57${v.replace(/^0/, "")}`;
  if (oferta.contacto_canal === "whatsapp") return `https://wa.me/57${v}`;
  if (oferta.contacto_canal === "web") return v;
  return null;
}

const sitioDe = (url) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
};

// El primer número del texto publicado, para el enlace tel: (01 8000 ... o fijo con indicativo).
function telefonoMarcable(texto) {
  const primero = String(texto).split("·")[0].replace(/\(gratuita\)/i, "");
  const d = primero.replace(/\D/g, "");
  if (d.length < 7) return d; // línea corta nacional (por ejemplo, 195): se marca tal cual
  return d.startsWith("018000") ? d : `+57${d}`;
}

const primerEnlace = (oferta) => String(oferta.url_fuente ?? "").split(" | ")[0];

// "Cómo contactar a la entidad" (T8): el contacto que publicó la entidad, o, en el catálogo de
// referencia, el canal de acceso y el sitio oficial de la fuente. Nunca un contacto inventado.
function Contacto({ oferta }) {
  const propia = oferta.origen === "entidad";
  const enlace = propia ? enlaceDeContacto(oferta) : null;
  const externo = enlace && !enlace.startsWith("mailto:") && !enlace.startsWith("tel:");
  return (
    <section className="mt-6 border-t border-tinta pt-4" aria-labelledby="of-contacto">
      <h3 id="of-contacto" className="m-0 mb-2 text-base font-semibold">Cómo contactar a la entidad</h3>
      {propia ? (
        <p className="m-0">
          {enlace ? (
            <a href={enlace} className="font-semibold text-tinta" {...(externo ? { target: "_blank", rel: "noopener noreferrer" } : {})}>
              {textoDeContacto(oferta)}
            </a>
          ) : (
            <span className="font-semibold">{textoDeContacto(oferta)}</span>
          )}
          {oferta.contacto_horario ? <span className="block text-sm text-secundario">{oferta.contacto_horario}</span> : null}
        </p>
      ) : oferta.contacto_telefono || oferta.contacto_correo ? (
        <div className="m-0 grid gap-1">
          {oferta.contacto_telefono && (
            <p className="m-0">
              <a href={`tel:${telefonoMarcable(oferta.contacto_telefono)}`} className="font-semibold text-tinta">
                {oferta.contacto_telefono}
              </a>
            </p>
          )}
          {oferta.contacto_correo && (
            <p className="m-0">
              {oferta.contacto_correo.includes("@") ? (
                <a href={`mailto:${oferta.contacto_correo}`} className="text-tinta">{oferta.contacto_correo}</a>
              ) : (
                oferta.contacto_correo
              )}
            </p>
          )}
          {oferta.contacto_alcance === "general_oferente" && (
            <p className="m-0 text-sm text-secundario">Es la línea general de {oferta.oferente}, no una línea exclusiva de esta oferta.</p>
          )}
        </div>
      ) : (
        <p className="m-0 text-sm">
          {CANALES[oferta.canal_acceso] ?? oferta.canal_acceso}. Los datos de contacto están en el sitio oficial de la entidad.
        </p>
      )}
      <a
        href={oferta.contacto_url_info || primerEnlace(oferta)}
        target="_blank"
        rel="noopener noreferrer"
        className={`${variantesDeBoton({ variante: "secundario" })} mt-3`}
      >
        Pedir más información
      </a>
      {!propia && oferta.contacto_evidencia && (
        <p className="m-0 mt-2 text-xs text-secundario">
          Contacto tomado de{" "}
          <a href={oferta.contacto_evidencia} target="_blank" rel="noopener noreferrer" className="break-all text-tinta">
            {sitioDe(oferta.contacto_evidencia)}
          </a>
          {oferta.contacto_fecha ? `, consultado el ${formatearFecha(oferta.contacto_fecha)}` : ""}.
        </p>
      )}
    </section>
  );
}

// Fragmento de malla hexagonal: la forma de las zonas de TRAZA, distinta por foco. Monocromo.
function Malla({ semilla }) {
  const celdas = [];
  for (let fila = 0; fila < 4; fila += 1) {
    for (let col = 0; col < 6; col += 1) {
      const x = col * 30 + (fila % 2) * 15;
      const y = fila * 26;
      const lleno = (col * 7 + fila * 3 + semilla) % 5 === 0;
      celdas.push(
        <polygon
          key={`${fila}-${col}`}
          points={[0, 1, 2, 3, 4, 5].map((k) => {
            const a = (Math.PI / 3) * k + Math.PI / 6;
            return `${(x + 15 + 14 * Math.cos(a)).toFixed(1)},${(y + 15 + 14 * Math.sin(a)).toFixed(1)}`;
          }).join(" ")}
          fill={lleno ? "currentColor" : "none"}
          fillOpacity={lleno ? 0.18 : 0}
          stroke="currentColor"
          strokeWidth="1"
          strokeOpacity="0.55"
        />,
      );
    }
  }
  return (
    <svg viewBox="0 0 195 110" aria-hidden="true" focusable="false">
      {celdas}
    </svg>
  );
}

const FOCOS = ["credito", "dinero", "garantia", "especie", "punto_de_venta", "comercializacion", "asistencia_tecnica", "formacion", "proteccion_social", "otro"];

// Tipos de apoyo con imagen propia en public/oferta/<foco>.webp. Vacío: todas usan la portada
// tipográfica y no se pide ningún archivo que no existe.
const FOCOS_CON_IMAGEN = new Set([]);

// Portada: imagen del foco si está en FOCOS_CON_IMAGEN; si no, portada tipográfica.
export function Portada({ foco, etiqueta }) {
  const [conImagen, setConImagen] = useState(FOCOS_CON_IMAGEN.has(foco));
  return (
    <div className="of-portada">
      {conImagen && <img src={`/oferta/${foco}.webp`} alt="" loading="lazy" onError={() => setConImagen(false)} />}
      {!conImagen && (
        <>
          <Malla semilla={Math.max(0, FOCOS.indexOf(foco))} />
          <p className="of-portada-texto m-0">{etiqueta}</p>
        </>
      )}
    </div>
  );
}

function Fila({ termino, children }) {
  if (!children) return null;
  return (
    <>
      <dt>{termino}</dt>
      <dd>{children}</dd>
    </>
  );
}

export function Detalle({ oferta, cruce, abierta, alCerrar, origen }) {
  if (!oferta) return null;
  return (
    <Dialogo open={abierta} onOpenChange={(v) => !v && alCerrar()}>
      <ContenidoDeDialogo titulo={oferta.nombre} descripcion={`${oferta.oferente} · ${oferta.nivel_etiqueta}`} origen={origen}>
        <Portada foco={oferta.foco} etiqueta={oferta.foco_etiqueta} />
        {cruce && (
          <section className="mt-6" aria-labelledby="of-por-que">
            <h3 id="of-por-que" className="m-0 mb-2 text-base font-semibold">Por qué le puede servir</h3>
            <ul className="of-motivos">{cruce.motivos.map((m) => <li key={m}>{m}</li>)}</ul>
            {cruce.por_confirmar.length > 0 && (
              <>
                <h3 className="m-0 mt-4 mb-2 text-base font-semibold">Confirme con la entidad</h3>
                <ul className="of-motivos">{cruce.por_confirmar.map((m) => <li key={m}>{m}</li>)}</ul>
              </>
            )}
            <p className="mt-3 text-xs text-secundario">Es una sugerencia por reglas, no una aprobación. La entidad decide.</p>
          </section>
        )}
        {oferta.descripcion && oferta.descripcion !== oferta.monto_texto && <p className="mt-6 mb-0">{oferta.descripcion}</p>}
        <Contacto oferta={oferta} />
        <dl className="of-datos mt-6">
          <Fila termino="Tipo de apoyo">{oferta.foco_etiqueta}</Fila>
          <Fila termino="Dónde aplica">{oferta.lugar}</Fila>
          <Fila termino="Monto o condiciones">{oferta.monto_texto}</Fila>
          <Fila termino="Requisitos">{oferta.requisitos}</Fila>
          <Fila termino="Registro">{FORMALIDAD[oferta.formalidad_minima]}</Fila>
          <Fila termino="Certificado del sismo">{oferta.requiere_rud === "si" ? "Lo pide" : "No lo pide"}</Fila>
          <Fila termino="Cómo se accede">{CANALES[oferta.canal_acceso] ?? oferta.canal_acceso}</Fila>
          <Fila termino="Estado">{oferta.estado === "publicada" ? "Abierta" : "Cerrada"}</Fila>
          <Fila termino="Verificación">
            {oferta.origen === "entidad"
              ? "Publicada por la entidad en TRAZA"
              : oferta.verificacion === "verificada" ? "Verificada en la fuente" : "Por verificar con la entidad"}
          </Fila>
          {oferta.fecha_cierre && <Fila termino="Cierra el">{formatearFecha(oferta.fecha_cierre)}</Fila>}
        </dl>
        <p className="mt-6 text-xs text-secundario">
          Fuente:{" "}
          {oferta.url_fuente.split(" | ").map((u, i, todas) => {
            const sitio = (x) => { try { return new URL(x).hostname.replace(/^www\./, ""); } catch { return x; } };
            const repetido = todas.filter((x) => sitio(x) === sitio(u)).length > 1;
            return (
              <span key={u}>
                {i > 0 && " · "}
                <a href={u} target="_blank" rel="noopener noreferrer" className="break-all text-tinta">
                  {sitio(u)}{repetido ? ` (${i + 1})` : ""}
                </a>
              </span>
            );
          })}
          {" "}· consultada el {formatearFecha(oferta.fecha_consulta)}
          {oferta.fecha_corte_fuente ? ` · corte de la fuente: ${oferta.fecha_corte_fuente}` : ""} · código {oferta.codigo}
        </p>
      </ContenidoDeDialogo>
    </Dialogo>
  );
}

export function Tarjeta({ oferta, cruce, alAbrir }) {
  const boton = useRef(null);
  return (
    <article className="of-tarjeta">
      <Portada foco={oferta.foco} etiqueta={oferta.foco_etiqueta} />
      <div className="of-cuerpo">
        <p className="of-entidad">{oferta.oferente}</p>
        <h3 className="of-nombre">{oferta.nombre}</h3>
        <dl className="of-datos">
          <Fila termino="Dónde">{oferta.lugar}</Fila>
          <Fila termino="Apoyo">{oferta.foco_etiqueta}</Fila>
          <Fila termino="Requisito">{FORMALIDAD[oferta.formalidad_minima]}</Fila>
        </dl>
        <ul className="of-chips" aria-label="Características">
          {oferta.vinculo_sismo === "si" && <li className="of-chip of-chip-cielo">Por el sismo</li>}
          <li className="of-chip">
            {oferta.origen === "entidad" ? "Publicada por la entidad" : oferta.verificacion === "verificada" ? "Verificada" : "Por verificar"}
          </li>
          <li className="of-chip">{CANALES[oferta.canal_acceso] ?? oferta.canal_acceso}</li>
          {oferta.estado === "cerrada" && <li className="of-chip">Cerrada</li>}
        </ul>
        {cruce && (
          <ul className="of-motivos mt-2" aria-label="Por qué le puede servir">
            {cruce.motivos.slice(0, 2).map((m) => <li key={m}>{m}</li>)}
          </ul>
        )}
        <div className="of-pie">
          <Boton ref={boton} variante="secundario" onClick={() => alAbrir(oferta, cruce, boton)} aria-label={`Ver detalle de ${oferta.nombre}`}>
            Ver detalle
          </Boton>
        </div>
      </div>
    </article>
  );
}

export function usarDetalle() {
  const [abierto, setAbierto] = useState(null);
  return {
    abierto,
    abrir: (oferta, cruce, origen) => setAbierto({ oferta, cruce, origen }),
    cerrar: () => setAbierto(null),
  };
}
