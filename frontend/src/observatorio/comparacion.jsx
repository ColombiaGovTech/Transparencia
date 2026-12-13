// Las tres ciudades lado a lado, con las cifras que la API publicó en el mismo corte: cuántas de las
// personas registradas confirmaron con su QR que recibieron el apoyo. Si una de las dos cifras está
// protegida, no hay proporción y se dice por qué; nunca se estima.
import { formatearNumero } from "../comun/formato.js";
import { esNumero, proporciones, textoDeCifra } from "./cifras-datos.js";

export function Comparacion({ ciudades, actual }) {
  const filas = proporciones(ciudades);
  if (filas.length < 2) return null;
  return (
    <section aria-labelledby="titulo-comparacion" className="mt-10">
      <h2 id="titulo-comparacion">Registrados que ya confirmaron su apoyo, por ciudad</h2>
      <p className="mt-1 text-sm text-secundario">Confirmados por quien recibe sobre personas registradas, en el mismo corte. Cuenta solo la confirmación con el QR de quien recibe.</p>
      <ol className="m-0 mt-4 list-none p-0">
        {filas.map((f) => (
          <li key={f.ciudad} className="grid grid-cols-[7rem_1fr_auto] items-center gap-3 border-b border-regla py-3" aria-current={f.ciudad === actual || undefined}>
            <span className={f.ciudad === actual ? "font-semibold" : undefined}>{f.ciudad}</span>
            <span className="block h-3 bg-hundido" aria-hidden="true">
              {f.porcentaje !== null && <span className="block h-full bg-cielo-tinta" style={{ width: `${f.porcentaje}%` }} />}
            </span>
            <span className="cifras text-right text-sm">
              {f.porcentaje !== null ? (
                <><strong className="text-base">{f.porcentaje} %</strong> · {formatearNumero(f.conf)} de {formatearNumero(f.reg)}</>
              ) : (
                <span className="text-secundario">Sin proporción: {!esNumero(f.reg) ? `registrados ${textoDeCifra(f.reg).toLowerCase()}` : f.reg === 0 ? "nadie registrado todavía" : `confirmados ${textoDeCifra(f.conf).toLowerCase()}`}</span>
              )}
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}
