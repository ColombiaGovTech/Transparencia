// Puntaje de recepción previa (marco del #14; el cálculo real es del #17). Se consulta por
// jornada: los candidatos de su zona, de menor a mayor probabilidad. El orden orienta y no
// excluye a nadie (regla 8). Solo quien opera en la entidad lo ve.
import { useEffect, useState } from "react";
import { abreviarCodigo, formatearFecha, formatearFechaHora, formatearNumero, formatearProporcion } from "../comun/formato.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Seleccion } from "../comun/ui/campo.jsx";
import { Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { Encabezado } from "./encabezado.jsx";
import { TEXTOS } from "./roles.js";

function Candidatos({ jornadaId, nombre }) {
  const ruta = `/api/entregas/jornadas/${encodeURIComponent(jornadaId)}/candidatos`;
  const { estado, datos, error, consultadoEn, recargar } = usarConsulta(ruta);
  const filas = datos?.datos ?? [];
  return (
    <div aria-live="polite" className="mt-6">
      <h2 className="mt-0">Candidatos de {nombre}</h2>
      {estado === "cargando" && <Cargando mensaje="Cargando candidatos…" />}
      {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} />}
      {datos && estado !== "error" && filas.length === 0 && <Vacio>Esta jornada no tiene candidatos por incluir en su zona.</Vacio>}
      {estado !== "error" && filas.length > 0 && (
        <>
          <p className="m-0 mb-2 text-sm text-secundario">
            {formatearNumero(filas.length)} {filas.length === 1 ? "candidato" : "candidatos"}, de menor a mayor probabilidad
          </p>
          <div className="overflow-x-auto" role="region" aria-label="Tabla: candidatos" tabIndex={0}>
            <table className="w-full border-collapse text-sm">
              <caption className="sr-only">Candidatos de la jornada</caption>
              <thead>
                <tr className="border-b border-tinta text-xs uppercase tracking-wider">
                  <th scope="col" className="px-2 py-3 text-left font-semibold">Negocio</th>
                  <th scope="col" className="px-2 py-3 text-right font-semibold">Negocios</th>
                  <th scope="col" className="px-2 py-3 text-right font-semibold">Probabilidad</th>
                </tr>
              </thead>
              <tbody>
                {filas.map((f) => (
                  <tr key={f.beneficiario_id} className="border-b border-regla">
                    <td className="px-2 py-2">{(f.negocios ?? []).join(", ") || `Beneficiario ${abreviarCodigo(f.beneficiario_id)}`}</td>
                    <td className="cifras px-2 py-2 text-right">{formatearNumero(f.negocio_ids?.length ?? 0)}</td>
                    <td className="cifras px-2 py-2 text-right">{formatearProporcion(f.probabilidad)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      {datos && estado !== "error" && (
        <Procedencia>
          Fuente: API de TRAZA, GET {ruta}. Datos ficticios. Consultado el {formatearFechaHora(consultadoEn)} (hora de Bogotá).
        </Procedencia>
      )}
    </div>
  );
}

export default function Puntaje() {
  const { estado, datos, error, recargar } = usarConsulta("/api/entregas/jornadas");
  const [escogida, setEscogida] = useState("");
  const [consultada, setConsultada] = useState(null);
  const jornadas = (datos?.datos ?? []).filter((j) => !j.anulado_en);

  // Al llegar, la próxima jornada desde hoy (o la más reciente) queda escogida y consultada:
  // la pantalla nunca abre vacía con un botón inactivo.
  useEffect(() => {
    if (escogida || jornadas.length === 0) return;
    const hoy = new Date(Date.now() - 5 * 60 * 60 * 1000).toISOString().slice(0, 10);
    const ordenadas = [...jornadas].sort((a, b) => String(a.fecha).localeCompare(String(b.fecha)));
    const proxima = ordenadas.find((j) => String(j.fecha) >= hoy) ?? ordenadas[ordenadas.length - 1];
    setEscogida(proxima.id);
    setConsultada(proxima.id);
  }, [jornadas.length]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <section aria-labelledby="titulo-pagina">
      <Encabezado titulo="Puntaje de recepción previa">Candidatos de cada jornada, de menor a mayor probabilidad de haber recibido. Ordena, no excluye.</Encabezado>
      {estado === "cargando" && <Cargando mensaje="Cargando jornadas…" />}
      {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} />}
      {datos && estado !== "error" && jornadas.length === 0 && <Vacio>{TEXTOS.vacio}</Vacio>}
      {estado !== "error" && jornadas.length > 0 && (
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            if (escogida) setConsultada(escogida);
          }}
        >
          <Campo etiqueta="Jornada" ayuda="El orden sirve para ver primero a quien no ha recibido; nadie queda excluido por su puntaje.">
            {(p) => (
              <Seleccion
                {...p}
                value={escogida}
                onChange={(e) => {
                  setEscogida(e.target.value);
                  setConsultada(null); // la tabla no queda mostrando otra jornada
                }}
              >
                {jornadas.map((j) => (
                  <option key={j.id} value={j.id}>
                    {formatearFecha(j.fecha)} · {j.nombre ?? "Jornada"} · {j.zona_codigo ?? "sin zona"}
                  </option>
                ))}
              </Seleccion>
            )}
          </Campo>
          <Boton type="submit" variante="secundario" className="justify-self-start">
            Ver candidatos
          </Boton>
        </form>
      )}
      {consultada && (
        <Candidatos
          key={consultada}
          jornadaId={consultada}
          nombre={(() => {
            const j = jornadas.find((x) => x.id === consultada);
            return j ? `${j.nombre ?? "la jornada"} (${formatearFecha(j.fecha)}, ${j.zona_codigo ?? "sin zona"})` : "la jornada";
          })()}
        />
      )}
    </section>
  );
}
