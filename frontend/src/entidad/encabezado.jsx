// Encabezado de una pantalla del portal: antetítulo del área y título que nombra la tarea.
export function Encabezado({ titulo, antetitulo = "Portal de la entidad" }) {
  return (
    <>
      <p className="m-0 mb-2 text-xs font-semibold uppercase tracking-[0.15em] text-secundario">{antetitulo}</p>
      <h1 id="titulo-pagina">{titulo}</h1>
    </>
  );
}
