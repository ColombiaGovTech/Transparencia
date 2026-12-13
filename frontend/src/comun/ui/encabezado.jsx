// Encabezado de una pantalla de tarea (lineamientos, "Tipografía y jerarquía"): antetítulo que
// orienta, título de tarea de 2 rem en seminegrita y una línea que dice para qué sirve. Las
// acciones de la pantalla, si las hay, van a la derecha en escritorio y debajo en celular.
// Lleva la malla hexagonal en azul cielo como textura tenue (estilos.css, "Vida de la interfaz")
// y, si la pantalla la pide, una fotografía real con su pie encima del título.
import { Foto } from "./foto.jsx";

export function Encabezado({ antetitulo, titulo, children, acciones, foto }) {
  return (
    <header className="relative mb-8 border-b border-regla pb-6">
      {foto && <Foto foto={foto} prioridad proporcion="aspect-[16/7] md:aspect-[21/5]" tamanos="(min-width: 48rem) 80vw, 100vw" className="mb-6" />}
      <span aria-hidden="true" className="textura-hex pointer-events-none absolute inset-y-0 right-0 w-1/2 max-w-[28rem]" style={foto ? { top: "auto", height: "7rem" } : undefined} />
      <div className="relative flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0 max-w-[48rem]">
          {antetitulo && <p className="m-0 mb-2 text-xs font-semibold uppercase tracking-[0.15em] text-cielo-tinta">{antetitulo}</p>}
          <h1 id="titulo-pagina" className="m-0 text-xl font-semibold">
            {titulo}
          </h1>
          {children && <div className="mt-2 text-sm text-secundario">{children}</div>}
        </div>
        {acciones && <div className="flex flex-wrap gap-2">{acciones}</div>}
      </div>
    </header>
  );
}
