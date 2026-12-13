// Importaciones de archivos CSV y XLSX con mapeo asistido editable y certeza de fuente (#15).
// Habla el contrato de src/app/modulos/ingesta/rutas.py; las rutas y los campos viven en importaciones-datos.js.
import { useState } from "react";
import { enviar } from "../comun/api.js";
import { formatearFechaHora, formatearNumero } from "../comun/formato.js";
import { sesionActual } from "../comun/sesion.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Aviso, Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { Encabezado } from "./encabezado.jsx";
import {
  agruparPorArchivo, CAMPOS_DESTINO, rotuloDelCampo, CERTEZA_MAXIMA, camposDelEnvio, mapeoInicial, RUTA_IMPORTAR, RUTA_PREVIA,
} from "./importaciones-datos.js";
import { TEXTOS } from "./roles.js";
import { recordarImportacion } from "./importaciones-recientes.js";
import { Campo, Entrada } from "../comun/ui/campo.jsx";

const RUTA = "/api/ingesta/registros-ayuda?incluir_anuladas=true";
export default function Importaciones() {
  const rol = sesionActual()?.rol;
  const puedeOperar = rol === "entidad" || rol === "admin";
  const { estado, datos, error, consultadoEn, recargar } = usarConsulta(RUTA);
  const grupos = agruparPorArchivo(datos?.datos);

  const [archivo, setArchivo] = useState(null);
  const [certeza, setCerteza] = useState("0.75");
  const [previa, setPrevia] = useState(null);
  const [mapeo, setMapeo] = useState({});
  const [hoja, setHoja] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [mensaje, setMensaje] = useState(null);
  const [errorForm, setErrorForm] = useState(null);

  function formulario(campos) {
    const fd = new FormData();
    for (const [clave, valor] of campos) fd.append(clave, valor);
    return fd;
  }

  async function previsualizar(e, hojaElegida = hoja) {
    e?.preventDefault?.();
    if (!archivo) return;
    setEnviando(true);
    setErrorForm(null);
    setMensaje(null);
    try {
      const r = await enviar(RUTA_PREVIA, { cuerpo: formulario(camposDelEnvio({ archivo, hoja: hojaElegida })) });
      setPrevia(r);
      setHoja(r?.hoja || hojaElegida || "");
      setMapeo(mapeoInicial(r));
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
      const r = await enviar(RUTA_IMPORTAR, { cuerpo: formulario(camposDelEnvio({ archivo, hoja, mapeo, certeza })) });
      recordarImportacion({ id: r?.importacion_id, filas: r?.guardadas ?? 0 });
      setPrevia(null);
      setArchivo(null);
      setHoja("");
      const filas = (n, una, varias) => `${formatearNumero(n)} ${n === 1 ? una : varias}`;
      const porRevisar = r?.filas_por_revisar ? `, ${filas(r.filas_por_revisar, "por revisar", "por revisar")}` : "";
      const yaEstaban = r?.ya_existian ? `, ${filas(r.ya_existian, "ya estaba guardada", "ya estaban guardadas")}` : "";
      setMensaje(`Importación guardada: ${filas(r?.guardadas ?? 0, "fila nueva", "filas nuevas")}${porRevisar}${yaEstaban}.`);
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
        <div className="mb-8 space-y-4 border-b border-regla pb-6">
          <h2 className="mt-0 text-lg">Importar archivo CSV o XLSX</h2>
          <p className="text-sm text-secundario">
            El mapeo es una propuesta: usted revisa cada columna y confirma la certeza de la fuente (máximo 0,90).
          </p>
          {mensaje && <Aviso titulo={mensaje} />}
          {errorForm && <Aviso titulo="No se pudo completar la importación" tono="alarma" rol="alert">{errorForm}</Aviso>}
          <form onSubmit={previsualizar} className="flex flex-wrap items-end gap-3">
            <div className="grid gap-2">
              <span id="etiqueta-archivo" className="text-sm font-semibold">Archivo (.csv o .xlsx)</span>
              <div className="flex flex-wrap items-center gap-3">
                <label className="inline-flex min-h-11 cursor-pointer items-center rounded-pildora border border-control bg-panel px-5 text-sm font-semibold hover:bg-hundido focus-within:outline focus-within:outline-[3px] focus-within:outline-offset-[3px] focus-within:outline-tinta">
                  Elegir archivo
                  <input
                    type="file"
                    accept=".csv,.xlsx"
                    aria-labelledby="etiqueta-archivo"
                    className="sr-only"
                    onChange={(e) => {
                      setArchivo(e.target.files?.[0] ?? null);
                      setPrevia(null);
                    }}
                  />
                </label>
                <span className="text-sm text-secundario">{archivo ? archivo.name : "Ningún archivo elegido"}</span>
              </div>
            </div>
            <Campo etiqueta="Certeza de la fuente (0 a 0,90)" className="w-56">
              {(c) => <Entrada {...c} type="number" step="0.05" min="0" max="0.9" inputMode="decimal" value={certeza} onChange={(e) => setCerteza(e.target.value)} />}
            </Campo>
            <Boton type="submit" variante="secundario" enviando={enviando} disabled={!archivo}>
              Previsualizar mapeo
            </Boton>
          </form>

          {previa && (
            <div className="space-y-3 border-t border-regla pt-3">
              {previa.hojas?.length > 1 && (
                <label className="block text-sm text-tinta">
                  Hoja del libro
                  <select
                    value={hoja}
                    onChange={(e) => { setHoja(e.target.value); previsualizar(null, e.target.value); }}
                    className="mt-1 block rounded-md border border-control bg-fondo px-3 py-1.5 text-sm"
                  >
                    {!hoja && <option value="">Elija una hoja</option>}
                    {previa.hojas.map((h) => <option key={h} value={h}>{h}</option>)}
                  </select>
                </label>
              )}
              <p className="text-sm font-medium text-tinta">
                Vista previa: {formatearNumero(previa.filas_leidas ?? 0)} filas leídas
                {previa.filas_listas != null && (
                  <> · {formatearNumero(previa.filas_listas)} listas · {formatearNumero(previa.filas_por_revisar ?? 0)} por revisar · {formatearNumero(previa.filas_excluidas ?? 0)} excluidas</>
                )}
                . Revise el mapeo antes de confirmar.
              </p>
              {previa.aviso && <p className="text-sm text-secundario">{previa.aviso}</p>}
              {previa.obligatorios_sin_columna?.length > 0 && (
                <p role="alert" className="text-sm text-alarma">
                  Falta asignar: {previa.obligatorios_sin_columna.map(rotuloDelCampo).join(", ")}.
                </p>
              )}
              <div className="grid gap-2 sm:grid-cols-2">
                {(previa.mapeo ?? []).map((a) => (
                  <label key={a.columna} className="flex items-center justify-between gap-2 rounded border border-regla bg-fondo px-3 py-2 text-sm">
                    <span className="truncate font-medium">{a.encabezado || `Columna ${Number(a.columna) + 1}`}</span>
                    <select
                      value={mapeo[String(a.columna)] ?? ""}
                      onChange={(e) => setMapeo((prev) => ({ ...prev, [String(a.columna)]: e.target.value }))}
                      className="rounded border border-control bg-panel px-2 py-1 text-xs"
                    >
                      <option value="">Sin asignar</option>
                      {CAMPOS_DESTINO.map((c) => (
                        <option key={c.nombre} value={c.nombre}>{c.rotulo}</option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
              {previa.filas_con_problemas?.length > 0 && (
                <details className="text-sm text-tinta">
                  <summary className="cursor-pointer">Filas que no se guardarán como listas ({formatearNumero(previa.filas_con_problemas.length)})</summary>
                  <ul className="mt-2 space-y-1">
                    {previa.filas_con_problemas.map((f) => (
                      <li key={f.fila}>Fila {formatearNumero(f.fila)}: {(f.motivos ?? []).join(" ")}</li>
                    ))}
                  </ul>
                </details>
              )}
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
