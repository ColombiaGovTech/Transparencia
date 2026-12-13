// Embudo de la ciudad (pasos I4 y C2): de quien se registró a quien confirmó con su QR. Lee las
// mismas cifras de la tira, del mismo corte; el navegador no resta ni deduce pasos protegidos.
import { cn } from "../comun/ui/cn.js";
import { EXPLICACION_PROTEGIDO, pasosDe, textoDeCifra, tipoDeCifra } from "./cifras-datos.js";

export function Embudo({ total, ciudad, k }) {
  if (!total) return null;
  const pasos = pasosDe(total);
  return (
    <section aria-labelledby="titulo-embudo" className="mt-8">
      <h2 id="titulo-embudo">Personas en cada paso de la entrega, {ciudad}</h2>
      <p className="mt-1 text-sm text-secundario">
        Personas distintas en cada paso; cada paso es parte del anterior. Una diferencia de menos de {k} personas entre dos pasos también se protege.
      </p>
      <ol className="m-0 mt-4 list-none p-0">
        {pasos.map((p, i) => {
          const tipo = tipoDeCifra(p.valor);
          return (
            <li key={p.titulo} className="grid grid-cols-[1.5rem_1fr_auto] items-baseline gap-x-3 border-b border-regla py-3 sm:grid-cols-[1.5rem_14rem_1fr_6rem]">
              <span className="cifras text-xs text-secundario" aria-hidden="true">{i + 1}</span>
              <span>
                <span className="block font-semibold">{p.titulo}</span>
                <span className="block text-xs text-secundario">{p.detalle}</span>
              </span>
              <span className="col-span-3 col-start-2 row-start-2 mt-2 block h-3 sm:col-span-1 sm:col-start-3 sm:row-start-1 sm:mt-0" aria-hidden="true">
                {p.ancho !== null ? (
                  <span className="block h-full bg-cielo" style={{ width: `${Math.max(p.ancho, 1)}%` }} />
                ) : (
                  <span className={cn("block h-full border", tipo === "sin-dato" ? "border-dashed border-control" : "border-dotted border-cielo-tinta bg-cielo-fondo")} />
                )}
              </span>
              <span
                className={cn("cifras col-start-3 row-start-1 text-right text-lg font-semibold sm:col-start-4", tipo !== "numero" && "text-sm font-normal text-secundario")}
                title={tipo === "protegido" ? EXPLICACION_PROTEGIDO : undefined}
              >
                {textoDeCifra(p.valor)}
              </span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
