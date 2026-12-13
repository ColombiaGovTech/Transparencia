// Raíz de la interfaz: lee el hash, decide la pantalla con rutas.js y carga la página de su área
// por separado (import dinámico). Así el código de las áreas con sesión no viaja en la primera
// carga del observatorio (ADR 0012, riesgo sobre el ADR 0009), aunque siga siendo público.
import { Component, lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Entrada } from "./entrada.jsx";
import { ENTORNO } from "./entorno.js";
import { Marco } from "./marco.jsx";
import { areasVisibles, resolver } from "./rutas.js";
import { cerrarSesion, sesionActual, tomarAviso } from "./sesion.js";
import { Cargando, ErrorDeCarga } from "./ui/estado.jsx";

const componentes = new Map(); // una sola versión perezosa por página
function componenteDe(pagina) {
  if (!componentes.has(pagina)) componentes.set(pagina, lazy(pagina.cargar));
  return componentes.get(pagina);
}

function usarHash() {
  const [hash, setHash] = useState(() => window.location.hash);
  useEffect(() => {
    const alCambiar = () => setHash(window.location.hash);
    window.addEventListener("hashchange", alCambiar);
    return () => window.removeEventListener("hashchange", alCambiar);
  }, []);
  return [hash, setHash];
}

function Mensaje({ titulo, children }) {
  return (
    <section aria-labelledby="titulo-pagina">
      <h1 id="titulo-pagina">{titulo}</h1>
      <p>{children}</p>
    </section>
  );
}

export function Aplicacion({ areas }) {
  const [hash, setHash] = usarHash();
  const [, setVersion] = useState(0); // la sesión vive fuera de React: se repinta al cambiarla
  const sesion = sesionActual();
  const destino = resolver({ hash, sesion, areas });
  const visibles = useMemo(() => areasVisibles(areas, sesion), [areas, sesion?.rol, sesion?.nombre]);
  const primera = useRef(true);

  useEffect(() => {
    if (destino.redirigir && destino.redirigir !== window.location.hash) {
      window.history.replaceState(null, "", destino.redirigir);
      setHash(destino.redirigir);
    }
  }, [destino.redirigir, setHash]);

  const titulo = destino.pagina?.titulo ?? (destino.tipo === "entrada" ? "Entrada" : "TRAZA");
  useEffect(() => {
    document.title = `${titulo} · TRAZA${ENTORNO === "production" ? "" : ` (${ENTORNO})`}`;
    if (!primera.current) document.getElementById("contenido")?.focus({ preventScroll: true });
    primera.current = false;
  }, [titulo, hash]);

  const salir = () => {
    cerrarSesion();
    window.location.hash = "#/entrada";
    setVersion((v) => v + 1);
  };

  let contenido;
  if (destino.tipo === "entrada") {
    contenido = (
      <Entrada
        aviso={tomarAviso()}
        alEntrar={() => {
          window.location.hash = "#/";
          setVersion((v) => v + 1);
        }}
      />
    );
  } else if (destino.tipo === "denegada") {
    contenido = <Mensaje titulo="Acceso denegado">Su rol no incluye esta área. Escoja una del menú.</Mensaje>;
  } else if (destino.tipo === "sin-rol") {
    contenido = (
      <Mensaje titulo="Cuenta sin rol asignado">
        Su cuenta no tiene un rol asignado en esta organización. Pida a la persona que administra su organización que le asigne uno.
      </Mensaje>
    );
  } else if (destino.tipo === "inexistente") {
    contenido = <Mensaje titulo="No existe esa pantalla">Escoja una del menú.</Mensaje>;
  } else {
    const Pagina = componenteDe(destino.pagina);
    contenido = (
      <ErrorDePantalla key={hash}>
        <Suspense fallback={<Cargando mensaje={`Cargando ${destino.pagina.titulo.toLowerCase()}…`} />}>
          <Pagina />
        </Suspense>
      </ErrorDePantalla>
    );
  }

  return (
    <Marco sesion={sesion} areas={visibles} actual={{ areaId: destino.area?.id ?? destino.tipo, paginaId: destino.pagina?.ruta }} alSalir={salir}>
      {contenido}
    </Marco>
  );
}

// Si la página o su archivo no cargan (red caída al pedir el trozo de la página), se dice y se
// ofrece reintentar, sin pantalla en blanco.
class ErrorDePantalla extends Component {
  state = { error: null };
  static getDerivedStateFromError(error) {
    return { error };
  }
  componentDidCatch(error) {
    console.error(error);
  }
  render() {
    if (this.state.error) return <ErrorDeCarga error={{ estado: 0 }} alReintentar={() => window.location.reload()} />;
    return this.props.children;
  }
}
