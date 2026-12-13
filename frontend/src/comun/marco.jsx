// Marco de toda pantalla: franja negra con la marca, el rótulo de datos ficticios, el entorno
// (si no es production) y la persona; navegación por área en un menú lateral plegable que recuerda
// su estado (en celular es un cajón cerrado al llegar); y el contenido. La franja con el rótulo
// está en TODAS las pantallas, también en la entrada y en lo público.
import { useEffect, useRef, useState } from "react";
import { ENTORNO } from "./entorno.js";
import { nombreDeRol } from "./roles.js";
import { ROTULO } from "./sesion.js";
import { Boton } from "./ui/boton.jsx";
import { cn } from "./ui/cn.js";

const LLAVE_MENU = "traza.menu-plegado";
const ES_ESCRITORIO = "(min-width: 48rem)";
const esEscritorio = () => globalThis.matchMedia?.(ES_ESCRITORIO).matches ?? true;

function leerPlegado() {
  try {
    return localStorage.getItem(LLAVE_MENU) === "1";
  } catch {
    return false;
  }
}

export function Marco({ sesion, areas, actual, alSalir, children }) {
  const [plegado, setPlegado] = useState(() => (esEscritorio() ? leerPlegado() : true));
  const [altoFranja, setAltoFranja] = useState(60);
  const franja = useRef(null);
  const botonMenu = useRef(null);
  const menu = useRef(null);

  // El cajón del celular arranca justo debajo de la franja, que cambia de alto según el ancho y
  // según haya sesión: se mide en vez de suponerlo.
  useEffect(() => {
    const nodo = franja.current;
    if (!nodo || typeof ResizeObserver === "undefined") return;
    const medir = () => setAltoFranja(nodo.getBoundingClientRect().height);
    medir();
    const observador = new ResizeObserver(medir);
    observador.observe(nodo);
    return () => observador.disconnect();
  }, []);

  // En celular, al abrir el cajón el foco entra en él y Esc lo cierra devolviendo el foco a Menú.
  useEffect(() => {
    if (plegado || esEscritorio()) return;
    menu.current?.querySelector("a, button")?.focus();
    const alTeclear = (e) => {
      if (e.key === "Escape") {
        setPlegado(true);
        botonMenu.current?.focus();
      }
    };
    document.addEventListener("keydown", alTeclear);
    return () => document.removeEventListener("keydown", alTeclear);
  }, [plegado]);

  useEffect(() => {
    if (!esEscritorio()) setPlegado(true); // al cambiar de pantalla en celular, el cajón se cierra
  }, [actual?.areaId, actual?.paginaId]);

  // Quien ya tiene sesión no necesita registrarse: esas áreas salen del menú (la dirección sigue
  // funcionando). Con sesión, lo propio va primero y lo público después de una regla.
  const publico = !sesion; // lo público lleva encabezado mínimo, sin menú lateral en escritorio
  const enMenu = (sesion ? areas.filter((a) => !a.soloSinSesion) : areas)
    .map((a) => ({ ...a, paginas: a.paginas.filter((p) => p.enMenu !== false) }))
    .filter((a) => a.paginas.length > 0)
    .map((a, i) => ({ a, i }))
    .sort((x, y) => (sesion ? Number(!!x.a.publica) - Number(!!y.a.publica) : 0) || x.i - y.i)
    .map(({ a }) => a);

  const alternar = () => {
    const nuevo = !plegado;
    setPlegado(nuevo);
    if (esEscritorio()) {
      try {
        localStorage.setItem(LLAVE_MENU, nuevo ? "1" : "0");
      } catch {
        /* sin almacenamiento: no se recuerda */
      }
    }
  };

  return (
    <>
      <a href="#contenido" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-panel focus:p-3" onClick={(e) => { e.preventDefault(); document.getElementById("contenido")?.focus(); }}>
        Saltar al contenido
      </a>
      <header ref={franja} className="franja sticky top-0 z-30 flex flex-wrap items-center gap-x-4 gap-y-2 bg-tinta px-4 py-2 text-inverso">
        <Boton ref={botonMenu} variante="franja" className={publico ? "md:hidden" : undefined} aria-controls="menu" aria-expanded={!plegado} onClick={alternar}>
          Menú
        </Boton>
        <span className="inline-flex items-center gap-2 text-base font-semibold tracking-[0.2em]">
          <span aria-hidden="true" className="inline-block size-2 rounded-pildora bg-cielo" />
          TRAZA
        </span>
        {ENTORNO !== "production" && (
          <span className="rounded-pildora border border-inverso px-3 py-0.5 text-xs">
            <span className="md:hidden">Datos ficticios</span>
            <span className="max-md:hidden">{ROTULO}</span>
          </span>
        )}
        {ENTORNO !== "production" && <span className="rounded-pildora border border-inverso px-3 py-0.5 text-xs max-md:hidden">Entorno: {ENTORNO}</span>}
        {publico && (
          <nav aria-label="Secciones públicas" className="ml-auto flex items-center gap-1 max-md:hidden">
            {enMenu.flatMap((area) =>
              area.paginas.map((p) => {
                const esActual = area.id === actual?.areaId && p.ruta === actual?.paginaId;
                return (
                  <a
                    key={`${area.id}-${p.ruta}`}
                    href={`#/${area.id}/${p.ruta}`}
                    aria-current={esActual ? "page" : undefined}
                    className={cn("inline-flex min-h-11 items-center rounded-pildora px-4 text-sm text-inverso no-underline hover:bg-inverso hover:text-tinta", esActual && "underline decoration-cielo decoration-2 underline-offset-8")}
                  >
                    {p.titulo}
                  </a>
                );
              }),
            )}
            {actual?.areaId !== "entrada" && (
              <Boton variante="franja" asChild className="ml-2">
                <a href="#/entrada">Entrar</a>
              </Boton>
            )}
          </nav>
        )}
        {sesion && (
          <span className="ml-auto text-sm max-md:hidden">
            {sesion.nombre} · {nombreDeRol(sesion.rol)}
          </span>
        )}
      </header>
      <div className="flex min-h-[calc(100vh-var(--alto-franja,3.75rem))]" style={{ "--alto-franja": `${altoFranja}px` }}>
        <nav
          id="menu"
          ref={menu}
          aria-label="Áreas de trabajo"
          style={{ "--alto-franja": `${altoFranja}px` }}
          hidden={plegado}
          className={cn(
            "w-72 shrink-0 border-r border-regla bg-panel p-4",
            publico && "md:hidden",
            "max-md:fixed max-md:bottom-0 max-md:left-0 max-md:top-[var(--alto-franja)] max-md:z-40 max-md:w-[min(18rem,85vw)] max-md:overflow-y-auto max-md:border-tinta",
          )}
        >
          {(sesion || ENTORNO !== "production") && (
            <div className="mb-4 border-b border-regla pb-3 text-sm md:hidden">
              {sesion && (
                <p className="m-0 font-semibold">
                  {sesion.nombre} · {nombreDeRol(sesion.rol)}
                </p>
              )}
              <p className="m-0 text-secundario">
                {ROTULO}
                {ENTORNO !== "production" && ` · Entorno: ${ENTORNO}`}
              </p>
            </div>
          )}
          {enMenu.map((area, i) => (
            <section key={area.id} className={cn("mb-4", sesion && area.publica && !enMenu[i - 1]?.publica && i > 0 && "mt-2 border-t border-regla pt-4")}>
              <h2 className="m-0 mb-1 text-xs font-semibold uppercase tracking-[0.15em] text-secundario">{area.titulo}</h2>
              <ul className="m-0 list-none p-0">
                {area.paginas.map((p) => {
                  const esActual = area.id === actual?.areaId && p.ruta === actual?.paginaId;
                  return (
                    <li key={p.ruta}>
                      <a
                        href={`#/${area.id}/${p.ruta}`}
                        aria-current={esActual ? "page" : undefined}
                        className={cn("block min-h-11 border-b border-regla px-2 py-2.5 no-underline hover:bg-hundido", esActual && "bg-cielo-fondo font-semibold")}
                      >
                        {p.titulo}
                      </a>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
          {sesion ? (
            <Boton variante="secundario" className="mt-2 w-full" onClick={alSalir}>
              Salir
            </Boton>
          ) : (
            actual?.areaId !== "entrada" && (
              <Boton variante="secundario" asChild className="mt-2 w-full">
                <a href="#/entrada">Entrar</a>
              </Boton>
            )
          )}
        </nav>
        <main id="contenido" tabIndex={-1} className="min-w-0 flex-1 px-4 py-6 outline-none md:px-10 md:py-8">
          <div key={`${actual?.areaId}/${actual?.paginaId}`} className="aparece">
            {children}
          </div>
        </main>
      </div>
    </>
  );
}
