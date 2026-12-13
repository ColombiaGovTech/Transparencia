// Entregas de la entidad y resolución humana de entregas observadas (#19).
import { useCallback, useEffect, useState } from "react";
import { enviar, obtener } from "../comun/api.js";
import { sesionActual } from "../comun/sesion.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { cn } from "../comun/ui/cn.js";
import { Aviso, Cargando, Vacio } from "../comun/ui/estado.jsx";
import { EtiquetaEstado } from "../comun/ui/etiqueta-estado.jsx";
import { claveDeEstado, nombreDeEstado } from "../comun/estados-entrega.js";
import { abreviarCodigo } from "../comun/formato.js";
import { Encabezado } from "./encabezado.jsx";
import { unir } from "./operativo-datos.js";
import { TEXTOS } from "./roles.js";

export default function Entregas() {
  const rol = sesionActual()?.rol;
  const puedeOperar = rol === "entidad" || rol === "admin";

  const [filas, setFilas] = useState([]);
  const [filtro, setFiltro] = useState("todas");
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState(null);
  const [aviso, setAviso] = useState(null);
  const [enviando, setEnviando] = useState(false);
  const [abierta, setAbierta] = useState(null);
  const [resultado, setResultado] = useState("se_desestima");
  const [motivo, setMotivo] = useState("");
  const [pagina, setPagina] = useState(0);

  const cargar = useCallback(async () => {
    setCargando(true);
    setError(null);
    try {
      const [r, j, n] = await Promise.all([
        obtener("/api/entregas/entregas?incluir_anuladas=true"),
        obtener("/api/entregas/jornadas").catch(() => ({ datos: [] })),
        obtener("/api/registro/negocios").catch(() => ({ datos: [] })),
      ]);
      const entregas = r?.datos ?? [];
      // Nombre de negocio y jornada para leer la fila; si esas consultas fallan, queda el código.
      const nombres = new Map(unir({ entregas, negocios: n?.datos ?? [], jornadas: j?.datos ?? [] }).map((x) => [x.id, x]));
      setFilas(entregas.map((e) => ({ ...e, negocio: nombres.get(e.id)?.negocio ?? null, jornada: nombres.get(e.id)?.jornada ?? null, zona: nombres.get(e.id)?.zona ?? null })));
    } catch (e) {
      setError(e.message || "No se pudieron cargar las entregas.");
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    cargar();
  }, [cargar]);

  async function resolver(e, id) {
    e.preventDefault();
    if (!motivo.trim()) return;
    setEnviando(true);
    setError(null);
    setAviso(null);
    try {
      await enviar(`/api/entregas/entregas/${id}/resolucion`, {
        cuerpo: { resultado, motivo: motivo.trim() },
      });
      setAbierta(null);
      setMotivo("");
      setAviso("Observación resuelta y registrada en el historial.");
      await cargar();
    } catch (err) {
      setError(err.message);
    } finally {
      setEnviando(false);
    }
  }

  const ORDEN = ["observada", "cancelada", "reportada", "en_camino", "asignada", "programada", "confirmada"];
  const conClave = filas.map((f) => ({ ...f, clave: claveDeEstado(f) }));
  const conteo = conClave.reduce((m, f) => m.set(f.clave, (m.get(f.clave) ?? 0) + 1), new Map());
  const visibles = (filtro === "todas" ? conClave : conClave.filter((f) => f.clave === filtro)).sort(
    (a, b) => ORDEN.indexOf(a.clave) - ORDEN.indexOf(b.clave) || String(a.negocio ?? "").localeCompare(String(b.negocio ?? ""), "es"),
  );

  const POR_PAGINA = 20;
  const paginas = Math.max(1, Math.ceil(visibles.length / POR_PAGINA));
  const actual = Math.min(pagina, paginas - 1);
  const enPagina = visibles.slice(actual * POR_PAGINA, (actual + 1) * POR_PAGINA);
  const filtrar = (v) => { setFiltro(v); setPagina(0); };

  return (
    <div>
      <Encabezado titulo="Entregas">Seguimiento de estados y revisión humana de las entregas observadas. Las observadas van primero.</Encabezado>

      {aviso && <Aviso titulo={aviso} />}
      {error && <Aviso titulo="No se pudo completar la acción" tono="alarma" rol="alert">{error}</Aviso>}

      <div className="mb-4 flex flex-wrap items-end gap-4">
        <Campo etiqueta="Estado" className="w-72">
          {(c) => (
            <Seleccion {...c} value={filtro} onChange={(e) => filtrar(e.target.value)}>
              <option value="todas">Todos los estados ({filas.length})</option>
              {ORDEN.filter((k) => conteo.get(k)).map((k) => (
                <option key={k} value={k}>
                  {nombreDeEstado(k)} ({conteo.get(k)})
                </option>
              ))}
            </Seleccion>
          )}
        </Campo>
        {filtro !== "todas" && (
          <Boton variante="texto" onClick={() => filtrar("todas")}>
            Limpiar filtro
          </Boton>
        )}
        <p className="m-0 ml-auto text-sm text-secundario" role="status">
          <span className="cifras">{visibles.length}</span> de <span className="cifras">{filas.length}</span> entregas
        </p>
      </div>

      {cargando ? (
        <Cargando mensaje="Cargando entregas" />
      ) : visibles.length === 0 ? (
        <Vacio accion={filtro !== "todas" && <Boton variante="secundario" onClick={() => filtrar("todas")}>Limpiar filtro</Boton>}>
          {filtro !== "todas" ? "Ninguna entrega tiene ese estado." : TEXTOS.vacio}
        </Vacio>
      ) : (
        <ul className="m-0 list-none border-t border-tinta p-0">
          {enPagina.map((f) => {
            const enRevision = abierta === f.id;
            return (
              <li key={f.id} className={cn("border-b border-regla py-3", enRevision && "bg-hundido px-3")}>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="m-0 flex flex-wrap items-center gap-2 font-semibold">
                      <EtiquetaEstado estado={f.clave} />
                      {f.negocio ?? `Beneficiario ${abreviarCodigo(f.beneficiario_id)}`}
                    </p>
                    <p className="m-0 mt-1 text-sm text-secundario">
                      {f.jornada ?? `Jornada ${abreviarCodigo(f.jornada_id)}`}
                      {f.zona && ` · ${f.zona}`} · <span className="cifras">Entrega {abreviarCodigo(f.id)}</span>
                    </p>
                    {f.clave === "cancelada" && f.anulado_motivo && <p className="m-0 text-sm text-secundario">Motivo: {f.anulado_motivo}</p>}
                  </div>
                  {puedeOperar && f.estado === "observada" && !f.anulado_en && (
                    <Boton variante="secundario" aria-expanded={enRevision} onClick={() => setAbierta(enRevision ? null : f.id)}>
                      {enRevision ? "Cerrar" : "Resolver observación"}
                    </Boton>
                  )}
                </div>
                {enRevision && (
                  <form onSubmit={(e) => resolver(e, f.id)} className="mt-3 grid gap-4">
                    <Campo etiqueta="Resultado de la revisión">
                      {(c) => (
                        <Seleccion {...c} value={resultado} onChange={(e) => setResultado(e.target.value)}>
                          <option value="se_desestima">Desestimar la observación (vuelve al estado previo)</option>
                          <option value="se_sostiene">Sostener la observación (sigue en revisión)</option>
                        </Seleccion>
                      )}
                    </Campo>
                    <Campo etiqueta="Motivo de la resolución" ayuda="Queda en el historial de la entrega.">
                      {(c) => <Entrada {...c} required maxLength={500} value={motivo} onChange={(e) => setMotivo(e.target.value)} />}
                    </Campo>
                    <div>
                      <Boton type="submit" enviando={enviando}>
                        {enviando ? "Guardando" : "Guardar resolución"}
                      </Boton>
                    </div>
                  </form>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {paginas > 1 && (
        <nav aria-label="Páginas de entregas" className="mt-4 flex flex-wrap items-center gap-3">
          <Boton variante="secundario" disabled={actual === 0} onClick={() => setPagina(actual - 1)}>
            Anterior
          </Boton>
          <span className="cifras text-sm">
            Página {actual + 1} de {paginas}
          </span>
          <Boton variante="secundario" disabled={actual >= paginas - 1} onClick={() => setPagina(actual + 1)}>
            Siguiente
          </Boton>
        </nav>
      )}
    </div>
  );
}
