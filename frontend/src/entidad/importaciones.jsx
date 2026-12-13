// Archivos importados por la organización (marco del #14; importar con mapeo y revisión es del
// #15). Agrupa por archivo de origen los registros de ayuda de la sesión: la API ya devuelve solo
// los de la organización (CA-2).
import { formatearFechaHora, formatearNumero } from "../comun/formato.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { Encabezado } from "./encabezado.jsx";
import { agruparPorArchivo } from "./importaciones-datos.js";
import { TEXTOS } from "./roles.js";

const RUTA = "/api/ingesta/registros-ayuda?incluir_anuladas=true"; // los anulados también cuentan

export default function Importaciones() {
  const { estado, datos, error, consultadoEn, recargar } = usarConsulta(RUTA);
  const grupos = agruparPorArchivo(datos?.datos);
  return (
    <section aria-labelledby="titulo-pagina">
      <Encabezado titulo="Importaciones" />
      {estado === "cargando" && <Cargando mensaje="Cargando importaciones…" />}
      {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} />}
      {datos && estado !== "error" && grupos.length === 0 && <Vacio>{TEXTOS.vacio}</Vacio>}
      {estado !== "error" && grupos.length > 0 && (
        <>
          <p className="m-0 mb-2 text-sm text-secundario">
            {formatearNumero(grupos.length)} {grupos.length === 1 ? "archivo" : "archivos"}
          </p>
          <div className="overflow-x-auto" role="region" aria-label="Tabla: importaciones" tabIndex={0}>
            <table className="w-full border-collapse text-sm">
              <caption className="sr-only">Importaciones</caption>
              <thead>
                <tr className="border-b border-tinta text-xs uppercase tracking-wider">
                  <th scope="col" className="px-2 py-3 text-left font-semibold">Archivo</th>
                  <th scope="col" className="px-2 py-3 text-right font-semibold">Registros</th>
                  <th scope="col" className="px-2 py-3 text-right font-semibold">Anulados</th>
                  <th scope="col" className="hidden px-2 py-3 text-left font-semibold md:table-cell">Último registro</th>
                </tr>
              </thead>
              <tbody>
                {grupos.map((g) => (
                  <tr key={g.archivo} className="border-b border-regla">
                    <td className="px-2 py-2">{g.archivo}</td>
                    <td className="cifras px-2 py-2 text-right">{formatearNumero(g.registros)}</td>
                    <td className="cifras px-2 py-2 text-right">{formatearNumero(g.anulados)}</td>
                    <td className="hidden px-2 py-2 md:table-cell">{formatearFechaHora(g.ultimo)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {datos && estado !== "error" && (
        <Procedencia>
          Fuente: API de TRAZA, GET {RUTA}, agrupado por archivo de origen. Datos ficticios. Consultado el {formatearFechaHora(consultadoEn)} (hora de Bogotá).
        </Procedencia>
      )}
    </section>
  );
}
