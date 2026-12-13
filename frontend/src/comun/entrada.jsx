// Pantalla de entrada. Arriba, el ingreso real con correo y contraseña (issue #12): muestra tal
// cual el texto con que la API rechaza, el mismo exista o no la cuenta (#14 CL-1). Debajo, mientras
// staging esté en otro sitio que la API (ADR 0012), las personas ficticias de la sesión simulada,
// que la API rechaza en production.
import { useState } from "react";
import { ENTORNO } from "./entorno.js";
import { nombreDeRol } from "./roles.js";
import { entrar, iniciarSesion, personasDisponibles } from "./sesion.js";
import { Boton } from "./ui/boton.jsx";
import { Campo, Entrada as CampoTexto } from "./ui/campo.jsx";
import { Aviso } from "./ui/estado.jsx";
import { Foto } from "./ui/foto.jsx";
import { FOTOS } from "./fotos.js";

export function Entrada({ aviso, alEntrar }) {
  const [correo, setCorreo] = useState("");
  const [clave, setClave] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [rechazo, setRechazo] = useState(null);

  async function enviar(e) {
    e.preventDefault();
    if (enviando) return;
    setEnviando(true);
    setRechazo(null);
    const r = await entrar({ tipo: "correo", identificador: correo.trim(), clave });
    setEnviando(false);
    if (r.ok) alEntrar();
    else {
      setClave("");
      setRechazo(r.mensaje);
    }
  }

  return (
    <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,var(--tr-ancho-formulario))_minmax(0,1fr)] lg:gap-12">
      <section aria-labelledby="titulo-pagina" className="max-w-formulario">
        <h1 id="titulo-pagina">Iniciar sesión</h1>
        {aviso && <Aviso titulo={aviso} rol="alert" />}
        <form onSubmit={enviar} noValidate className="grid gap-4">
          <Campo etiqueta="Correo">
            {(p) => <CampoTexto {...p} type="email" autoComplete="username" required value={correo} onChange={(e) => setCorreo(e.target.value)} />}
          </Campo>
          <Campo etiqueta="Contraseña" ayuda="Doce caracteres o más.">
            {(p) => <CampoTexto {...p} type="password" autoComplete="current-password" required value={clave} onChange={(e) => setClave(e.target.value)} />}
          </Campo>
          {rechazo && (
            <p role="alert" className="m-0 border-t-2 border-alarma bg-alarma-fondo px-3 py-2 text-sm font-semibold text-alarma">
              {rechazo}
            </p>
          )}
          <Boton type="submit" enviando={enviando} className="justify-self-start">
            {enviando ? "Entrando…" : "Entrar"}
          </Boton>
        </form>

        {ENTORNO !== "production" && (
          <>
            <h2>Sesión simulada</h2>
            <p className="text-sm text-secundario">Solo con datos ficticios: cada persona ve lo que su rol permite en la API.</p>
            <ul className="m-0 list-none border-t border-regla p-0">
              {personasDisponibles().map((p) => (
                <li key={p.id} className="border-b border-regla">
                  <button
                    type="button"
                    className="flex min-h-11 w-full cursor-pointer flex-wrap items-baseline gap-x-3 px-2 py-2 text-left hover:bg-hundido"
                    onClick={() => {
                      if (iniciarSesion(p.id)) alEntrar();
                    }}
                  >
                    <span className="font-semibold">{p.nombre}</span>
                    <span className="text-sm text-secundario">
                      {nombreDeRol(p.rol)} · {p.organizacion}
                    </span>
                    <span aria-hidden="true" className="ml-auto text-sm">
                      Entrar →
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
      <Foto
        foto={FOTOS.caliChontaduroCarreta}
        prioridad
        proporcion="aspect-[16/9] lg:aspect-[4/5]"
        tamanos="(min-width: 64rem) 45vw, 100vw"
        className="order-first lg:order-none lg:sticky lg:top-24"
      />
    </div>
  );
}
