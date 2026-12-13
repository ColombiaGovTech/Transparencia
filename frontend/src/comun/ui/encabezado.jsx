// Encabezado de una pantalla de tarea (lineamientos, "Tipografía y jerarquía"): antetítulo que
// orienta, título de tarea de 2 rem en seminegrita y una línea que dice para qué sirve. Las
// acciones de la pantalla, si las hay, van a la derecha en escritorio y debajo en celular.
export function Encabezado({ antetitulo, titulo, children, acciones }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4 border-b border-regla pb-4">
      <div className="min-w-0 max-w-[48rem]">
        {antetitulo && <p className="m-0 mb-2 text-xs font-semibold uppercase tracking-[0.15em] text-cielo-tinta">{antetitulo}</p>}
        <h1 id="titulo-pagina" className="m-0 text-xl font-semibold">
          {titulo}
        </h1>
        {children && <div className="mt-2 text-sm text-secundario">{children}</div>}
      </div>
      {acciones && <div className="flex flex-wrap gap-2">{acciones}</div>}
    </header>
  );
}
