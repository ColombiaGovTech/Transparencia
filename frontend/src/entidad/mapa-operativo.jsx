// Mapa operativo de la entidad (marco del #14; el mapa es del #21).
import { formatearNumero } from "../comun/formato.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Cargando, ErrorDeCarga, Vacio } from "../comun/ui/estado.jsx";
import { Encabezado } from "./encabezado.jsx";
import { TEXTOS } from "./roles.js";

export default function MapaOperativo() {
  const { estado, datos, error, recargar } = usarConsulta("/api/entregas/jornadas");
  const activas = (datos?.datos ?? []).filter((j) => !j.anulado_en);
  return (
    <section aria-labelledby="titulo-pagina">
      <Encabezado titulo="Mapa operativo" />
      {estado === "cargando" && <Cargando mensaje="Cargando jornadas…" />}
      {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} />}
      {datos && activas.length === 0 && <Vacio>{TEXTOS.vacio}</Vacio>}
      {activas.length > 0 && (
        <p>
          {formatearNumero(activas.length)} {activas.length === 1 ? "jornada" : "jornadas"} con entregas para seguir en el mapa.
        </p>
      )}
    </section>
  );
}
