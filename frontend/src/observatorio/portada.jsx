// Portada del observatorio, que es la página de inicio sin sesión (pasos I1 a I3): qué es TRAZA en
// una línea, las cinco preguntas que responde sobre cada apoyo y las dos entradas, para el negocio
// afectado y para la entidad. Con sesión iniciada no se ofrecen las entradas.
import { sesionActual } from "../comun/sesion.js";
import { Boton } from "../comun/ui/boton.jsx";

const PREGUNTAS = [
  { pregunta: "Quién entrega", respuesta: "La entidad o la fundación" },
  { pregunta: "Quién recibe", respuesta: "El negocio afectado, sin nombre en lo público" },
  { pregunta: "Dónde", respuesta: "La zona de 500 m, nunca la dirección" },
  { pregunta: "Cuándo", respuesta: "La fecha de la entrega" },
  { pregunta: "Qué", respuesta: "El tipo de apoyo" },
];

export function Portada() {
  const conSesion = sesionActual() != null;
  return (
    <header className="mb-10">
      <p className="m-0 mb-3 text-xs font-semibold uppercase tracking-[0.15em] text-secundario">TRAZA · sismo de 2026</p>
      <h1 id="titulo-pagina" className="m-0 max-w-4xl text-[clamp(1.75rem,4.5vw,3.25rem)] leading-[1.08] font-normal">
        TRAZA muestra qué apoyo llegó a cada negocio afectado por el sismo en Cali, Pereira y Manizales, <em>sin exponer a nadie</em>.
      </h1>
      <ol className="m-0 mt-6 grid list-none grid-cols-1 border-t border-tinta p-0 sm:grid-cols-5" aria-label="Las cinco preguntas que TRAZA responde sobre cada apoyo">
        {PREGUNTAS.map((p) => (
          <li key={p.pregunta} className="border-b border-regla py-3 sm:border-b-0 sm:border-r sm:px-3 sm:first:pl-0 sm:last:border-r-0">
            <span className="block font-semibold">{p.pregunta}</span>
            <span className="block text-sm text-secundario">{p.respuesta}</span>
          </li>
        ))}
      </ol>
      {!conSesion && (
        <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center">
          <Boton asChild>
            <a href="#/registro/inicio">Soy un negocio afectado</a>
          </Boton>
          <Boton asChild variante="secundario">
            <a href="#/entrada">Represento una entidad</a>
          </Boton>
          <a href="#/registro/seguir" className="text-sm underline underline-offset-4 sm:ml-2">Ya me registré: seguir mi apoyo</a>
        </div>
      )}
      <div className="mt-4 flex flex-col gap-2 sm:flex-row-reverse sm:items-center sm:justify-start sm:gap-4">
        <Boton asChild variante="alarma">
          <a href="#/observatorio/denuncia">Denunciar una irregularidad</a>
        </Boton>
        <span className="text-sm text-secundario">Si vio algo irregular en la entrega de un apoyo. Es anónima.</span>
      </div>
    </header>
  );
}
