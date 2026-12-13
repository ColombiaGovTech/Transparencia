// Importaciones de archivos CSV y XLSX con mapeo asistido editable y certeza de fuente (#15).
import { useState } from "react";
import { enviar } from "../comun/api.js";
import { formatearFechaHora, formatearNumero } from "../comun/formato.js";
import { sesionActual } from "../comun/sesion.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { Encabezado } from "./encabezado.jsx";
import { agruparPorArchivo } from "./importaciones-datos.js";
import { TEXTOS } from "./roles.js";
import { recordarImportacion } from "./importaciones-recientes.js";

const RUTA = "/api/ingesta/registros-ayuda?incluir_anuladas=true";
const CAMPOS_OPCIONES = [
  "",
  "nombre",
  "documento",
  "tipo_documento",
  "negocio",
  "telefono",
  "ciudad",
  "direccion",
  "tipo_apoyo",
  "descripcion",
  "monto_cop",
  "fecha",
  "estado_entrega",
];

export default function Importaciones() {
  const rol = sesionActual()?.rol;
  const puedeOperar = rol === "entidad" || rol === "admin";
  const { estado, datos, error, consultadoEn, recargar } = usarConsulta(RUTA);
  const grupos = agruparPorArchivo(datos?.datos);

  const [archivo, setArchivo] = useState(null);
  const [certeza, setCerteza] = useState("0.75");
  const [previa, setPrevia] = useState(null);
  const [mapeo, setMapeo] = useState({});
  const [enviando, setEnviando] = useState(false);
  const [mensaje, setMensaje] = useState(null);
  const [errorForm, setErrorForm] = useState(null);

  async function previsualizar(e) {
    e.preventDefault();
    if (!archivo) return;
    setEnviando(true);
    setErrorForm(null);
    setMensaje(null);
    try {
      const fd = new FormData();
      fd.append("archivo", archivo);
      const r = await enviar("/api/ingesta/importaciones/previsualizar", { cuerpo: fd });
      setPrevia(r);
      const inicial = {};
      for (const col of r?.mapeo_propuesto || []) {
        inicial[col.columna] = col.campo || "";
      }
      setMapeo(inicial);
    } catch (err) {
      setErrorForm(err.message);
    } finally {
      setEnviando(false);
    }
  }

  async function confirmarImportacion() {
    if (!archivo) return;
    setEnviando(true);
    setErrorForm(null);
    setMensaje(null);
    try {
      const fd = new FormData();
      fd.append("archivo", archivo);
      fd.append("certeza", String(Math.min(0.9, Math.max(0, Number(certeza) || 0))));
      fd.append("mapeo", JSON.stringify(mapeo));
      const r = await enviar("/api/ingesta/importaciones", { cuerpo: fd });
      recordarImportacion({ id: r?.importacion_id, archivo: archivo?.name, filas: r?.guardadas ?? r?.total });
      setPrevia(null);
      setArchivo(null);
      setMensaje(`Importación guardada (${r?.guardadas ?? r?.total ?? 0} filas).`);
      recargar();
    } catch (err) {
      setErrorForm(err.message);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <section aria-labelledby="titulo-pagina" className="space-y-6">
      <Encabezado titulo="Importaciones" />

      {puedeOperar && (
        <div className="space-y-4 rounded-xl border border-regla bg-panel p-4">
          <h2 className="font-semibold text-tinta">Importar archivo CSV o XLSX</h2>
          <p className="text-sm text-secundario">
            El mapeo es una propuesta: usted revisa cada columna y confirma la certeza de la fuente (máximo 0,90).
          </p>
          {mensaje && (
            <div role="status" className="rounded-lg border border-marca/40 bg-marca/10 px-4 py-2 text-sm text-tinta">
              {mensaje}
            </div>
          )}
          {errorForm && (
            <div role="alert" className="rounded-lg border border-alarma bg-alarma-fondo px-4 py-2 text-sm text-alarma">
              {errorForm}
            </div>
          )}
          <form onSubmit={previsualizar} className="flex flex-wrap items-end gap-3">
            <label className="text-sm text-tinta">
              Archivo (.csv o .xlsx)
              <input
                type="file"
                accept=".csv,.xlsx"
                onChange={(e) => {
                  setArchivo(e.target.files?.[0] ?? null);
                  setPrevia(null);
                }}
                className="mt-1 block text-sm"
              />
            </label>
            <label className="text-sm text-tinta">
              Certeza de la fuente (0 a 0,90)
              <input
                type="number"
                step="0.05"
                min="0"
                max="0.9"
                value={certeza}
                onChange={(e) => setCerteza(e.target.value)}
                className="mt-1 block w-32 rounded-md border border-control bg-fondo px-3 py-1.5 text-sm"
              />
            </label>
            <Boton type="submit" variante="secundario" enviando={enviando} disabled={!archivo}>
              Previsualizar mapeo
            </Boton>
          </form>

          {previa && (
            <div className="space-y-3 border-t border-regla pt-3">
              <p className="text-sm font-medium text-tinta">
                Vista previa ({previa.total_filas ?? 0} filas). Ajuste el mapeo antes de confirmar:
              </p>
              <div className="grid gap-2 sm:grid-cols-2">
                {Object.keys(mapeo).map((col) => (
                  <label key={col} className="flex items-center justify-between gap-2 rounded border border-regla bg-fondo px-3 py-2 text-sm">
                    <span className="truncate font-medium">{col}</span>
                    <select
                      value={mapeo[col]}
                      onChange={(e) => setMapeo((prev) => ({ ...prev, [col]: e.target.value }))}
                      className="rounded border border-control bg-panel px-2 py-1 text-xs"
                    >
                      {CAMPOS_OPCIONES.map((op) => (
                        <option key={op} value={op}>{op || "Sin mapear"}</option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
              <div className="flex gap-2">
                <Boton onClick={confirmarImportacion} enviando={enviando}>
                  Confirmar importación
                </Boton>
                <Boton variante="secundario" onClick={() => setPrevia(null)}>
                  Descartar vista previa
                </Boton>
              </div>
            </div>
          )}
        </div>
      )}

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
