// Cifras del DANE de la ciudad, junto al mapa y no dentro de él: no son una capa, son contexto. La
// GEIH describe el área metropolitana y el IPM, el municipio; van en tarjetas separadas y nunca se
// suman ni se comparan entre sí. Cada cifra lleva su rótulo, su territorio y sus fechas.
import { tarjetasDeCiudad, NOTA_ESCALAS, NOTA_FACTORES } from "./capas-dane.js";
import { cn } from "../comun/ui/cn.js";
import filas from "./capas-dane/ciudades-dane.json";

function Tarjeta({ t }) {
  return (
    <div className="border-b border-regla px-3 py-3">
      <dt className="text-xs text-secundario">{t.titulo}</dt>
      <dd className="cifras m-0 mt-1 text-lg font-semibold"><span className="whitespace-nowrap">{t.texto}</span></dd>
      <dd className="m-0 mt-1 text-xs">{t.rotulo}</dd>
      <dd className="m-0 text-xs text-secundario">
        {t.territorio !== "Municipio" && <>{t.territorio.replace(/\.$/, "")}. </>}
        Publicado el {t.publicado}; consultado el {t.consultado}.{" "}
        <a href={t.url} target="_blank" rel="noopener noreferrer">Anexo del DANE</a>
      </dd>
    </div>
  );
}

function Grupo({ titulo, tarjetas, ciudad, columnas = false }) {
  if (tarjetas.length === 0) return null;
  return (
    <div className="min-w-0">
      <p className="m-0 border-t-2 border-t-cielo px-3 pt-2 text-xs font-semibold">{titulo}</p>
      <dl className={cn("m-0", columnas && "grid sm:grid-cols-2")} aria-label={`${titulo}, ${ciudad}`}>
        {tarjetas.map((t) => <Tarjeta key={t.clave} t={t} />)}
      </dl>
    </div>
  );
}

export function TarjetasDeCiudad({ ciudad, nivel: Nivel = "h3", enFila = false }) {
  const tarjetas = tarjetasDeCiudad(filas, ciudad);
  if (tarjetas.length === 0) return null;
  return (
    <section aria-label={`Cifras del DANE de ${ciudad}`}>
      <Nivel className="m-0 mb-2 text-sm font-semibold">Contexto de {ciudad}, cifras del DANE</Nivel>
      <div className={cn("grid gap-x-6 gap-y-2", enFila && "md:grid-cols-[2fr_1fr]")}>
        <Grupo titulo="Mercado laboral, área metropolitana (GEIH)" tarjetas={tarjetas.filter((t) => t.grupo === "geih")} ciudad={ciudad} columnas={enFila} />
        <Grupo titulo="Pobreza, municipio (censo 2018)" tarjetas={tarjetas.filter((t) => t.grupo === "ipm")} ciudad={ciudad} />
      </div>
      <p className="m-0 mt-2 text-xs text-secundario">{NOTA_ESCALAS} {NOTA_FACTORES}</p>
    </section>
  );
}
