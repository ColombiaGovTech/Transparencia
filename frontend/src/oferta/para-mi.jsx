// Oferta para mí (paso A4 del comerciante, ADR 0016): las ofertas que, por reglas, le pueden servir
// a su negocio, con el motivo de cada una y lo que debe confirmar con la entidad. No es una aprobación.
import { useEffect, useState } from "react";
import { obtener } from "../comun/api.js";
import { Campo, Seleccion } from "../comun/ui/campo.jsx";
import { Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { formatearNumero } from "../comun/formato.js";
import { Detalle, Tarjeta, usarDetalle } from "./comun.jsx";

export default function ParaMi() {
  const [estado, setEstado] = useState("cargando");
  const [negocios, setNegocios] = useState([]);
  const [elegido, setElegido] = useState(null);
  const [posibles, setPosibles] = useState([]);
  const [error, setError] = useState(null);
  const [intento, setIntento] = useState(0);
  const detalle = usarDetalle();

  useEffect(() => {
    let vigente = true;
    (async () => {
      setEstado("cargando");
      try {
        const lista = (await obtener("/api/registro/negocios"))?.datos ?? [];
        if (!vigente) return;
        setNegocios(lista);
        const propio = lista.find((n) => n.id === elegido) ?? lista[0] ?? null;
        if (!propio) return setEstado("listo");
        if (propio.id !== elegido) setElegido(propio.id);
        const r = await obtener(`/api/oferta/negocios/${propio.id}/posibles`);
        if (!vigente) return;
        setPosibles(r?.datos ?? []);
        setEstado("listo");
      } catch (e) {
        if (!vigente) return;
        setError(e);
        setEstado("error");
      }
    })();
    return () => { vigente = false; };
  }, [intento, elegido]);

  const negocio = negocios.find((n) => n.id === elegido) ?? null;

  return (
    <div>
      <p className="m-0 mb-2 text-xs font-semibold uppercase tracking-widest text-secundario">Oferta para mí</p>
      <h1>Apoyos que le pueden servir</h1>
      <p className="mt-0 max-w-[48rem] text-secundario">
        Las elegimos por reglas: dónde está su negocio, a qué se dedica y qué pide cada oferta. Revise lo que
        dice "Confirme con la entidad" antes de ir. La decisión es de la entidad que ofrece el apoyo.
      </p>
      <section className="mt-10" aria-busy={estado === "cargando"} aria-labelledby="of-mias">
        {estado === "cargando" && <Cargando mensaje="Buscando ofertas para su negocio." />}
        {estado === "error" && <ErrorDeCarga error={error} alReintentar={() => setIntento((n) => n + 1)} />}
        {negocios.length > 1 && (
          <Campo etiqueta="Negocio" className="mb-8">
            {(p) => (
              <Seleccion {...p} value={elegido ?? ""} onChange={(e) => setElegido(e.target.value)}>
                {negocios.map((n) => <option key={n.id} value={n.id}>{n.nombre}</option>)}
              </Seleccion>
            )}
          </Campo>
        )}
        {estado === "listo" && !negocio && (
          <Vacio>Todavía no tiene un negocio registrado. Cuando lo registre, aquí verá las ofertas que le pueden servir.</Vacio>
        )}
        {estado === "listo" && negocio && (
          <>
            <h2 id="of-mias" className="m-0 mb-6 text-lg font-semibold">
              {formatearNumero(posibles.length)} {posibles.length === 1 ? "oferta posible" : "ofertas posibles"} para {negocio.nombre}
            </h2>
            {posibles.length === 0 ? (
              <Vacio>Hoy ninguna oferta abierta coincide con su negocio. Vuelva a mirar: el catálogo se actualiza.</Vacio>
            ) : (
              <ul className="of-rejilla">
                {posibles.map((p) => (
                  <li key={p.oferta_codigo}>
                    <Tarjeta oferta={p.oferta} cruce={p} alAbrir={detalle.abrir} />
                  </li>
                ))}
              </ul>
            )}
            <Procedencia>
              Sugerencia por reglas, sin inteligencia artificial y sin usar su nombre, documento ni teléfono · fuente
              de cada oferta en su detalle
            </Procedencia>
          </>
        )}
      </section>
      <Detalle
        oferta={detalle.abierto?.oferta}
        cruce={detalle.abierto?.cruce}
        origen={detalle.abierto?.origen}
        abierta={Boolean(detalle.abierto)}
        alCerrar={detalle.cerrar}
      />
    </div>
  );
}
