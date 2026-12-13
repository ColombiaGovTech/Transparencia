// Seguir mi apoyo (#108): consulta pública con número de solicitud y teléfono, sin cuenta.
// No usa la sesión: llama a la ruta pública con `publico: true` y no envía credenciales.
import { useState } from "react";
import { enviar } from "../comun/api.js";
import { formatearFecha } from "../comun/formato.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada } from "../comun/ui/campo.jsx";
import { Procedencia, Vacio } from "../comun/ui/estado.jsx";

const ESTADOS = {
  programada: "Programada",
  asignada: "Asignada",
  en_camino: "En camino",
  reportada: "Reportada",
  confirmada: "Confirmada",
  observada: "Observada",
};

export default function Seguir() {
  const [numero, setNumero] = useState("");
  const [telefono, setTelefono] = useState("");
  const [resultado, setResultado] = useState(null);
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);

  async function consultar(e) {
    e.preventDefault();
    setOcupado(true);
    setError(null);
    setResultado(null);
    try {
      const r = await enviar("/api/registro/seguimiento", {
        cuerpo: { numero_solicitud: numero.trim(), telefono: telefono.trim() },
        publico: true,
      });
      setResultado(r);
    } catch (err) {
      setError(err);
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section aria-labelledby="titulo-pagina" className="max-w-3xl">
      <h1 id="titulo-pagina">Seguir mi apoyo</h1>
      <p className="mt-0 max-w-[48rem] text-secundario">
        Consulte el estado de su solicitud con el número que recibió al registrarse y su teléfono.
        No necesita crear una cuenta.
      </p>
      <p className="mt-2 max-w-[48rem] text-sm text-secundario">
        El número aparece al terminar el registro por chat, con la forma SOL-XXXXX-XXXXX. Si todavía no
        se ha registrado, <a href="#/registro/chat">regístrese aquí</a>.
      </p>

      <form className="mt-6 grid max-w-xl gap-4" onSubmit={consultar}>
        <Campo etiqueta="Número de solicitud" ayuda="Por ejemplo, SOL-7K3M9-Q2P4X.">
          {(p) => (
            <Entrada
              {...p}
              value={numero}
              onChange={(e) => setNumero(e.target.value.toUpperCase())}
              autoComplete="off"
              placeholder="SOL-XXXXX-XXXXX"
              required
            />
          )}
        </Campo>
        <Campo etiqueta="Teléfono celular" ayuda="El mismo que registró. No se muestra en pantalla.">
          {(p) => (
            <Entrada
              {...p}
              type="tel"
              inputMode="numeric"
              value={telefono}
              onChange={(e) => setTelefono(e.target.value)}
              autoComplete="tel"
              required
            />
          )}
        </Campo>
        <Boton type="submit" disabled={ocupado || !numero.trim() || !telefono.trim()} enviando={ocupado}>
          {ocupado ? "Consultando." : "Consultar"}
        </Boton>
      </form>

      {error && (
        <div role="alert" className="mt-6 border-t-2 border-alarma bg-alarma-fondo px-4 py-4">
          <p className="m-0 font-semibold text-alarma">{error.message}</p>
          {error.estado === 429 && (
            <p className="m-0 mt-1 text-sm">Espere unos minutos antes de volver a intentarlo.</p>
          )}
        </div>
      )}

      {resultado && (
        <section className="mt-8" aria-labelledby="titulo-resultado">
          <h2 id="titulo-resultado" className="mt-0">
            Solicitud {resultado.numero_solicitud}
          </h2>
          {resultado.apoyos.length === 0 ? (
            <Vacio>
              Todavía no tiene entregas registradas. Cuando una entidad programe o entregue su apoyo,
              aparecerá aquí.
            </Vacio>
          ) : (
            <ul className="m-0 grid list-none gap-3 p-0">
              {resultado.apoyos.map((a, i) => (
                <li key={`${a.apoyo}-${a.fecha}-${i}`} className="border-t border-regla py-3">
                  <p className="m-0 font-semibold">{a.apoyo}</p>
                  <p className="m-0 text-sm text-secundario">{a.entidad}</p>
                  <p className="m-0 mt-1 text-sm">
                    {a.fecha ? `Fecha: ${formatearFecha(a.fecha)}` : "Fecha por definir"} ·{" "}
                    <strong>{ESTADOS[a.estado] ?? a.estado}</strong>
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <Procedencia>
        Consulta pública sin cuenta. Solo se muestra el estado de su propia solicitud; no se
        muestran datos de otras personas.
      </Procedencia>
    </section>
  );
}
