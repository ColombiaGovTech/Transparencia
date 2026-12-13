// Denuncia de irregularidades (demostración). La persona llena el formulario y ve la confirmación,
// pero nada se guarda ni sale del navegador: no hay llamada a la API. La pantalla lo dice antes y
// después de enviar, para que nadie crea que una denuncia real llegó a una entidad. Es anónima:
// no pide nombre, documento ni teléfono.
import { useState } from "react";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { Aviso } from "../comun/ui/estado.jsx";

const TIPOS = {
  cobro: "Me cobraron o pidieron algo a cambio de un apoyo",
  no_recibido: "Figura como entregado pero no lo recibí",
  a_quien_no_corresponde: "Se entregó a quien no corresponde",
  datos: "Mal uso de mis datos personales",
  otra: "Otra irregularidad",
};
const CIUDADES = ["Cali", "Pereira", "Manizales", "Otra"];
const VACIA = { tipo: "", ciudad: "", entidad: "", fecha: "", descripcion: "" };
const MINIMO = 20;

const claseTexto =
  "min-h-32 w-full rounded-campo border border-control bg-panel px-3 py-2 text-base text-tinta aria-[invalid=true]:border-alarma";

const AVISO_DEMO =
  "Esta es una versión de demostración: la información no se guarda ni se envía a ninguna entidad. Si necesita hacer una denuncia real, use los canales oficiales de la entidad o de los organismos de control.";

export default function Denuncia() {
  const [datos, setDatos] = useState(VACIA);
  const [errores, setErrores] = useState({});
  const [enviada, setEnviada] = useState(false);
  // Al corregir un campo se quita su error; los demás siguen hasta el próximo envío.
  const poner = (campo) => (e) => {
    setDatos((d) => ({ ...d, [campo]: e.target.value }));
    setErrores(({ [campo]: _, ...resto }) => resto);
  };

  function enviar(e) {
    e.preventDefault();
    const nuevos = {};
    if (!datos.tipo) nuevos.tipo = "Escoja el tipo de irregularidad.";
    if (!datos.ciudad) nuevos.ciudad = "Escoja la ciudad.";
    if (datos.descripcion.trim().length < MINIMO) nuevos.descripcion = `Cuente qué pasó en al menos ${MINIMO} caracteres.`;
    setErrores(nuevos);
    if (Object.keys(nuevos).length) return;
    setEnviada(true); // demostración: no se llama a la API ni se guarda nada
    window.scrollTo({ top: 0 });
  }

  if (enviada) {
    return (
      <section aria-labelledby="titulo-pagina">
        <p className="m-0 text-xs font-semibold uppercase tracking-[0.14em] text-cielo-tinta">Denuncia de irregularidades</p>
        <h1 id="titulo-pagina" className="mt-2">Recibimos su denuncia</h1>
        <p className="max-w-formulario">
          Gracias por contarnos lo que pasó. Una denuncia ayuda a que el apoyo llegue a quien lo necesita.
        </p>
        <Aviso titulo="Demostración">{AVISO_DEMO}</Aviso>
        <div className="mt-6 flex flex-wrap gap-3">
          <Boton
            onClick={() => {
              setDatos(VACIA);
              setEnviada(false);
            }}
          >
            Hacer otra denuncia
          </Boton>
          <Boton asChild variante="secundario">
            <a href="#/observatorio/cifras">Volver al inicio</a>
          </Boton>
        </div>
      </section>
    );
  }

  return (
    <section aria-labelledby="titulo-pagina">
      <p className="m-0 text-xs font-semibold uppercase tracking-[0.14em] text-cielo-tinta">Denuncia de irregularidades</p>
      <h1 id="titulo-pagina" className="mt-2">Denunciar una irregularidad en la entrega de apoyos</h1>
      <p className="max-w-formulario">
        Cuéntenos si le cobraron por un apoyo, si figura una entrega que no recibió o si vio algo que no está bien. La denuncia es
        anónima: no le pedimos nombre, documento ni teléfono.
      </p>
      <Aviso titulo="Demostración">{AVISO_DEMO}</Aviso>

      <form className="mt-6 grid gap-5" onSubmit={enviar} noValidate>
        <Campo etiqueta="Qué pasó" error={errores.tipo}>
          {(c) => (
            <Seleccion {...c} value={datos.tipo} onChange={poner("tipo")}>
              <option value="">Escoja</option>
              {Object.entries(TIPOS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Seleccion>
          )}
        </Campo>
        <div className="grid max-w-formulario gap-4 md:grid-cols-2">
          <Campo etiqueta="Ciudad" error={errores.ciudad}>
            {(c) => (
              <Seleccion {...c} value={datos.ciudad} onChange={poner("ciudad")}>
                <option value="">Escoja</option>
                {CIUDADES.map((ciudad) => <option key={ciudad} value={ciudad}>{ciudad}</option>)}
              </Seleccion>
            )}
          </Campo>
          <Campo etiqueta="Cuándo pasó" ayuda="Opcional. Una fecha aproximada sirve.">
            {(c) => <Entrada {...c} type="date" value={datos.fecha} onChange={poner("fecha")} />}
          </Campo>
        </div>
        <Campo etiqueta="Entidad o programa" ayuda="Opcional. Por ejemplo, la alcaldía, la fundación o el nombre del apoyo.">
          {(c) => <Entrada {...c} maxLength={200} value={datos.entidad} onChange={poner("entidad")} />}
        </Campo>
        <Campo
          etiqueta="Cuente qué pasó"
          ayuda="Sin nombres ni números de documento de otras personas. Diga qué, dónde y cuándo."
          error={errores.descripcion}
        >
          {(c) => <textarea {...c} className={claseTexto} maxLength={3000} value={datos.descripcion} onChange={poner("descripcion")} />}
        </Campo>
        <div>
          <Boton type="submit">Enviar denuncia</Boton>
        </div>
      </form>
    </section>
  );
}
