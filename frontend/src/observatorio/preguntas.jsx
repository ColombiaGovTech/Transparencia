// Las cinco preguntas en la ciudad elegida, con cifras agrupadas del mismo corte: quién recibe y
// dónde remiten al embudo y al mapa; qué, quién entrega y cuándo se dibujan como barras. Una cifra
// protegida no se dibuja como barra ni como cero.
import { cn } from "../comun/ui/cn.js";
import { barrasDe, DIMENSIONES, EXPLICACION_PROTEGIDO, textoDeCifra, tipoDeCifra } from "./cifras-datos.js";

// Las direcciones de la app usan el hash (#/área/página): ir a una sección es desplazar, no navegar.
function IrA({ destino, children }) {
  return (
    <button type="button" className="mt-2 min-h-11 cursor-pointer text-left text-sm underline underline-offset-4" onClick={() => document.getElementById(destino)?.scrollIntoView({ behavior: "smooth", block: "start" })}>
      {children}
    </button>
  );
}

function Barras({ total, dimension }) {
  const filas = barrasDe(total, dimension.clave);
  if (filas.length === 0) return <p className="m-0 text-sm text-secundario">Sin entregas hechas en este corte.</p>;
  return (
    <ul className="m-0 list-none p-0">
      {filas.map((f) => {
        const tipo = tipoDeCifra(f.valor);
        return (
          <li key={f.categoria} className="border-b border-regla py-2">
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span>{f.rotulo}</span>
              <span className={cn("cifras", tipo === "numero" ? "font-semibold" : "text-secundario")} title={tipo === "protegido" ? EXPLICACION_PROTEGIDO : undefined}>
                {textoDeCifra(f.valor)}
              </span>
            </div>
            <span className="mt-1 block h-2" aria-hidden="true">
              {f.ancho !== null ? (
                <span className="block h-full bg-cielo-tinta" style={{ width: `${f.ancho}%` }} />
              ) : (
                <span className="block h-full border border-dotted border-cielo-tinta bg-cielo-fondo" />
              )}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export function Preguntas({ total, ciudad }) {
  if (!total) return null;
  return (
    <section aria-labelledby="titulo-preguntas" className="mt-8">
      <h2 id="titulo-preguntas">Las cinco preguntas en {ciudad}</h2>
      <p className="mt-1 text-sm text-secundario">Cifras agrupadas del mismo corte, sin nombres de personas ni de negocios. Una entrega hecha es una reportada por la entidad o confirmada por quien recibe.</p>
      <div className="mt-4 grid grid-cols-1 gap-x-8 gap-y-6 md:grid-cols-2 xl:grid-cols-5">
        <div className="min-w-0 border-t border-tinta pt-3">
          <h3 className="m-0 text-base">Quién recibe</h3>
          <p className="m-0 mt-1 text-xs text-secundario">Personas con negocio registrado</p>
          <p className="m-0 mt-3 text-sm"><span className="cifras text-lg font-semibold">{textoDeCifra(total.personas_registradas)}</span> registradas</p>
          <p className="m-0 mt-1 text-sm"><span className="cifras text-lg font-semibold">{textoDeCifra(total.personas_atendidas)}</span> confirmaron con su QR</p>
          <IrA destino="titulo-embudo">Ver el embudo</IrA>
        </div>
        <div className="min-w-0 border-t border-tinta pt-3">
          <h3 className="m-0 text-base">Dónde</h3>
          <p className="m-0 mt-1 text-xs text-secundario">Zonas de 500 m, nunca la dirección</p>
          <p className="m-0 mt-3 text-sm">El mapa y la tabla por zona muestran dónde se registraron los negocios y dónde llegó cada entrega.</p>
          <IrA destino="mapa-zonas">Ver el mapa</IrA>
        </div>
        {DIMENSIONES.map((d) => (
          <div key={d.clave} className="min-w-0 border-t border-tinta pt-3">
            <h3 className="m-0 text-base">{d.pregunta}</h3>
            <p className="m-0 mt-1 mb-2 text-xs text-secundario">{d.detalle}</p>
            <Barras total={total} dimension={d} />
          </div>
        ))}
      </div>
    </section>
  );
}
