// Tabla de una ruta de lectura de la API, con sus estados: cargando, error, vacío y con datos
// (lineamientos, "Tabla"). Reglas finas entre filas, sin franjas ni caja; encabezado en versalitas
// con botón de orden y aria-sort; cifras a la derecha y tabulares; "sin dato" en lo vacío; total
// arriba y procedencia abajo; registros anulados tachados pero visibles. "Ver →" abre el detalle
// con TODOS los campos del registro; la selección se marca con fondo hundido y seminegrita.
//
//   <TablaDeDatos titulo="Jornadas" singular="Jornada" endpoint="/api/entregas/jornadas"
//     columnas={[{ clave, titulo, tipo, ancho, decimales }]} vacio="Todavía no hay registros en esta área." />
//
// Tipos de columna: los de formato.js. `ancho: true` la oculta en celular (el detalle la muestra).
import { useMemo, useRef, useState } from "react";
import { ES_NUMERICO, formatearFechaHora, formatearNumero, formatearValor, SIN_DATO, titularClave } from "../formato.js";
import { ROTULO } from "../sesion.js";
import { usarConsulta } from "../usar-consulta.js";
import { Boton } from "./boton.jsx";
import { cn } from "./cn.js";
import { ContenidoDeDialogo, Dialogo } from "./dialogo.jsx";
import { Cargando, ErrorDeCarga, Procedencia, Vacio } from "./estado.jsx";

function comparar(a, b, columna) {
  const vacioA = a == null || a === "";
  const vacioB = b == null || b === "";
  if (vacioA || vacioB) return vacioA === vacioB ? 0 : vacioA ? 1 : -1; // lo vacío, al final
  if (ES_NUMERICO.has(columna?.tipo)) return Number(a) - Number(b);
  return String(a).localeCompare(String(b), "es");
}

export function textoDeProcedencia(endpoint, consultadoEn) {
  return `Fuente: API de TRAZA, GET ${endpoint}. ${ROTULO}. Consultado el ${formatearFechaHora(consultadoEn)} (hora de Bogotá).`;
}

export function DetalleDeRegistro({ abierto, alCambiar, titulo, codigo, registro, columnas = [], procedencia, origen }) {
  const porClave = new Map(columnas.map((c) => [c.clave, c]));
  return (
    <Dialogo open={abierto} onOpenChange={alCambiar}>
      {registro && (
        <ContenidoDeDialogo titulo={titulo} descripcion={codigo ? `Código ${codigo}` : undefined} origen={origen}>
          <dl className="m-0">
            {Object.keys(registro).map((clave) => {
              const col = porClave.get(clave);
              // En el detalle los códigos van completos; un campo "_en" sin columna es fecha y hora.
              const def = col ? (col.tipo === "codigo" ? {} : col) : { tipo: clave.endsWith("_en") ? "fechahora" : undefined };
              const texto = formatearValor(registro[clave], def);
              return (
                <div key={clave} className="grid grid-cols-[minmax(8rem,40%)_1fr] gap-3 border-b border-regla py-2">
                  <dt className="text-sm text-secundario">{col?.titulo ?? titularClave(clave)}</dt>
                  <dd className={cn("m-0 break-words text-sm", ES_NUMERICO.has(def.tipo) && "cifras", texto === SIN_DATO && "text-secundario")}>
                    {texto}
                  </dd>
                </div>
              );
            })}
          </dl>
          {procedencia && <Procedencia>{procedencia}</Procedencia>}
        </ContenidoDeDialogo>
      )}
    </Dialogo>
  );
}

export function TablaDeDatos({ titulo, singular = titulo, endpoint, columnas, vacio, codigoDe, mostrarTitulo = true }) {
  const { estado, datos, error, consultadoEn, recargar } = usarConsulta(endpoint);
  const [orden, setOrden] = useState(null); // { clave, direccion: 1 | -1 }
  const [seleccion, setSeleccion] = useState(null); // id del registro (o su posición si no trae id)
  const [abierto, setAbierto] = useState(false);
  const origen = useRef(null); // el botón "Ver →" que abrió el detalle
  const filas = useMemo(() => (Array.isArray(datos?.datos) ? datos.datos : []), [datos]);
  const ordenadas = useMemo(() => {
    const conIndice = filas.map((fila, i) => ({ fila, i }));
    if (!orden) return conIndice;
    const col = columnas.find((c) => c.clave === orden.clave);
    return [...conIndice].sort((a, b) => orden.direccion * comparar(a.fila[orden.clave], b.fila[orden.clave], col));
  }, [filas, orden, columnas]);

  const claveDe = (fila, i) => fila.id ?? `#${i}`;
  const registro = seleccion != null ? (filas.find((f, i) => claveDe(f, i) === seleccion) ?? null) : null;
  const abrir = (fila, i, boton) => {
    origen.current = boton;
    setSeleccion(claveDe(fila, i));
    setAbierto(true);
  };
  const codigo = (fila) => (codigoDe ? codigoDe(fila) : fila?.id);
  const procedencia = textoDeProcedencia(endpoint, consultadoEn);
  const primera = consultadoEn === null;
  // Sin respuesta del servidor (#14 CL-7) no quedan datos parciales en pantalla; con otro error sí se conservan.
  const sinRespuesta = estado === "error" && !error?.estado;
  const visibles = sinRespuesta ? [] : filas;

  return (
    <section aria-labelledby={mostrarTitulo ? "titulo-pagina" : undefined}>
      {mostrarTitulo && <h1 id="titulo-pagina">{titulo}</h1>}
      {estado === "cargando" && <Cargando mensaje={`Cargando ${titulo.toLowerCase()}…`} />}
      {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} conservado={!primera && visibles.length > 0} />}
      {!primera && filas.length === 0 && estado !== "error" && (
        <Vacio accion={<Boton variante="secundario" onClick={recargar}>Volver a consultar</Boton>}>{vacio}</Vacio>
      )}
      {visibles.length > 0 && (
        <div>
          <p className="m-0 mb-2 text-sm text-secundario">
            {formatearNumero(filas.length)} {filas.length === 1 ? "registro" : "registros"}
          </p>
          <div className="overflow-x-auto" role="region" aria-label={`Tabla: ${titulo}`} tabIndex={0}>
            <table className="w-full border-collapse text-sm">
              <caption className="sr-only">{titulo}</caption>
              <thead className="sticky top-0 bg-panel">
                <tr>
                  {columnas.map((c) => {
                    const activa = orden?.clave === c.clave;
                    return (
                      <th
                        key={c.clave}
                        scope="col"
                        aria-sort={activa ? (orden.direccion === 1 ? "ascending" : "descending") : "none"}
                        className={cn("border-b border-tinta p-0 text-xs font-semibold uppercase tracking-wider", ES_NUMERICO.has(c.tipo) ? "text-right" : "text-left", c.ancho && "hidden md:table-cell")}
                      >
                        <button
                          type="button"
                          className="min-h-11 w-full cursor-pointer px-2 text-inherit uppercase [text-align:inherit]"
                          onClick={() => setOrden(activa && orden.direccion === 1 ? { clave: c.clave, direccion: -1 } : { clave: c.clave, direccion: 1 })}
                        >
                          {c.titulo}
                          <span aria-hidden="true">{activa ? (orden.direccion === 1 ? " ↑" : " ↓") : ""}</span>
                        </button>
                      </th>
                    );
                  })}
                  <th scope="col" className="border-b border-tinta">
                    <span className="sr-only">Detalle</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {ordenadas.map(({ fila, i }) => {
                  const anulado = fila.anulado_en != null;
                  const elegida = seleccion === claveDe(fila, i);
                  return (
                    <tr
                      key={claveDe(fila, i)}
                      aria-current={elegida || undefined}
                      className={cn("cursor-pointer border-b border-regla hover:bg-hundido", elegida && "bg-cielo-fondo font-semibold")}
                      onClick={(e) => abrir(fila, i, e.currentTarget.querySelector("button[data-ver]"))}
                    >
                      {columnas.map((c) => {
                        const texto = formatearValor(fila[c.clave], c);
                        return (
                          <td
                            key={c.clave}
                            className={cn("px-2 py-2", ES_NUMERICO.has(c.tipo) && "cifras text-right", texto === SIN_DATO && "text-secundario", anulado && "line-through", c.ancho && "hidden md:table-cell")}
                          >
                            {texto}
                          </td>
                        );
                      })}
                      <td className="px-2 text-right">
                        <button
                          type="button"
                          className="min-h-11 cursor-pointer px-2 font-semibold underline underline-offset-4"
                          aria-label={`Ver el detalle: ${singular.toLowerCase()} ${codigo(fila) ?? ""}`.trim()}
                          data-ver=""
                          onClick={(e) => {
                            e.stopPropagation();
                            abrir(fila, i, e.currentTarget);
                          }}
                        >
                          Ver →
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {!primera && !sinRespuesta && <Procedencia>{procedencia}</Procedencia>}
      <DetalleDeRegistro
        abierto={abierto}
        alCambiar={setAbierto}
        titulo={singular}
        codigo={registro ? codigo(registro) : undefined}
        registro={registro}
        columnas={columnas}
        procedencia={procedencia}
        origen={origen}
      />
    </section>
  );
}
