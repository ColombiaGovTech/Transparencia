// Mapa operativo de la entidad (marco del #14; el mapa es del #21).
import { usarConsulta } from "../comun/usar-consulta.js";
import { formatearFechaHora, formatearNumero } from "../comun/formato.js";
import { Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { Encabezado } from "./encabezado.jsx";
import { TEXTOS } from "./roles.js";

export default function MapaOperativo() {
  const { estado, datos, error, consultadoEn, recargar } = usarConsulta("/api/entregas/jornadas");
  const activas = (datos?.datos ?? []).filter((j) => !j.anulado_en);
  return (
    <section aria-labelledby="titulo-pagina">
      <Encabezado titulo="Mapa operativo" />
      {estado === "cargando" && <Cargando mensaje="Cargando jornadas…" />}
      {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} />}
      {datos && estado !== "error" && activas.length === 0 && <Vacio>{TEXTOS.vacio}</Vacio>}
      {estado !== "error" && activas.length > 0 && (
        <>
          <p>
            {formatearNumero(activas.length)} {activas.length === 1 ? "jornada registrada" : "jornadas registradas"} en la organización. El mapa de sus entregas se agrega en esta pantalla.
          </p>
          <Procedencia>Fuente: API de TRAZA, GET /api/entregas/jornadas. Datos ficticios. Consultado el {formatearFechaHora(consultadoEn)} (hora de Bogotá).</Procedencia>
        </>
      )}
    </section>
  );
}
