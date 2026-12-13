// Tabla de una ruta de lectura de la API, con sus cuatro estados: cargando, error,
// vacío y con datos. Es la pieza que usa la página inicial de cada área.
//
//   montarTabla(contenedor, {
//     titulo: "Mis entregas",
//     singular: "Entrega",                   // título del detalle de un registro (opcional)
//     endpoint: "/api/entregas/entregas",
//     columnas: [{ clave, titulo, tipo, ancho }],   // tipos: ver formato.js. ancho: true la
//                                            // oculta en celular (el detalle siempre las muestra)
//     vacio: "Aquí aparecerán las entregas que te asignen.",
//     codigoDe: (fila) => fila.id,           // opcional: código del registro en el detalle
//     senal,                                  // AbortSignal que entrega el enrutador
//   })
//
// Reglas aplicadas (REGLAS-DISENO-ZENDA §11.2, §11.3 y §11.5): regla fina entre filas,
// sin franjas ni caja; encabezado fijo en versalitas con flecha de orden; números a la
// derecha y tabulares; "sin dato" en las celdas vacías; clic en la fila o "Ver →" abre el
// detalle; total arriba; procedencia abajo; anulados tachados pero visibles.
import { obtener } from "./api.js";
import { mostrarCarga } from "./carga.js";
import { abrirDetalle, cerrarDetalle } from "./detalle.js";
import { el, vaciar } from "./dom.js";
import { ES_NUMERICO, formatearFechaHora, formatearNumero, formatearValor, SIN_DATO } from "./formato.js";
import { ROTULO } from "./sesion.js";

const MENSAJE_POR_ESTADO = {
  403: "Tu rol no tiene permiso para ver esto.",
  404: "La ruta de datos no existe en esta versión de la API.",
};

function comparar(a, b, columna) {
  const vacioA = a == null || a === "";
  const vacioB = b == null || b === "";
  if (vacioA || vacioB) return vacioA === vacioB ? 0 : vacioA ? 1 : -1; // lo vacío, al final
  if (ES_NUMERICO.has(columna.tipo)) return Number(a) - Number(b);
  return String(a).localeCompare(String(b), "es");
}

export function montarTabla(contenedor, { titulo, singular = titulo, endpoint, columnas, vacio, codigoDe, senal }) {
  const encabezado = el("h1", { id: "titulo-pagina" }, titulo);
  const estado = el("div", { class: "estado" });
  const resultado = el("div", { class: "resultado" });
  contenedor.append(el("section", { "aria-labelledby": "titulo-pagina" }, encabezado, estado, resultado));

  let filas = [];
  let orden = null; // { clave, direccion: 1 | -1 }
  let seleccion = null; // id del registro seleccionado; se conserva al cerrar el detalle
  let consultadoEn = null;
  let cargando = false;

  const procedencia = () =>
    `Fuente: API de TRAZA, GET ${endpoint}. ${ROTULO}. Consultado el ${formatearFechaHora(consultadoEn)} (hora de Bogotá).`;

  function pintarTabla() {
    vaciar(resultado);
    const ordenadas = orden
      ? [...filas].sort((a, b) => orden.direccion * comparar(a[orden.clave], b[orden.clave], columnas.find((c) => c.clave === orden.clave)))
      : filas;

    const cabeza = columnas.map((c) => {
      const activa = orden?.clave === c.clave;
      return el(
        "th",
        {
          scope: "col",
          class: [ES_NUMERICO.has(c.tipo) ? "num" : "", c.ancho ? "solo-ancho" : ""].join(" ").trim(),
          "aria-sort": activa ? (orden.direccion === 1 ? "ascending" : "descending") : "none",
        },
        el(
          "button",
          {
            type: "button",
            class: "orden",
            onclick: () => {
              orden = activa && orden.direccion === 1 ? { clave: c.clave, direccion: -1 } : { clave: c.clave, direccion: 1 };
              pintarTabla();
            },
          },
          c.titulo,
          el("span", { "aria-hidden": "true", class: "flecha" }, activa ? (orden.direccion === 1 ? " ↑" : " ↓") : ""),
        ),
      );
    });

    const cuerpo = ordenadas.map((fila) => {
      const anulado = fila.anulado_en != null;
      const abrir = (origen) => {
        seleccion = fila.id;
        marcarSeleccion();
        abrirDetalle({
          titulo: singular,
          codigo: codigoDe ? codigoDe(fila) : fila.id,
          registro: fila,
          columnas,
          procedencia: procedencia(),
          origen,
        });
      };
      const celdas = columnas.map((c) => {
        const texto = formatearValor(fila[c.clave], c);
        const clases = [ES_NUMERICO.has(c.tipo) ? "num" : "", texto === SIN_DATO ? "sin-dato" : "", c.ancho ? "solo-ancho" : ""];
        return el("td", { class: clases.join(" ").trim() }, texto);
      });
      const boton = el(
        "button",
        {
          type: "button",
          class: "ver",
          "data-abre-detalle": true,
          "aria-label": `Ver el detalle: ${singular.toLowerCase()} ${codigoDe ? codigoDe(fila) : (fila.id ?? "")}`.trim(),
          onclick: (e) => {
            e.stopPropagation();
            abrir(e.currentTarget);
          },
        },
        "Ver →",
      );
      return el(
        "tr",
        {
          "data-id": fila.id,
          "data-abre-detalle": true,
          class: anulado ? "anulado" : "",
          onclick: (e) => abrir(e.currentTarget.querySelector(".ver")),
        },
        ...celdas,
        el("td", { class: "accion" }, boton),
      );
    });

    resultado.append(
      el("p", { class: "total" }, `${formatearNumero(filas.length)} ${filas.length === 1 ? "registro" : "registros"}`),
      el(
        "div",
        { class: "envoltura", role: "region", "aria-label": `Tabla: ${titulo}`, tabindex: "0" },
        el(
          "table",
          {},
          el("caption", { class: "solo-lector" }, titulo),
          el("thead", {}, el("tr", {}, ...cabeza, el("th", { scope: "col" }, el("span", { class: "solo-lector" }, "Detalle")))),
          el("tbody", {}, ...cuerpo),
        ),
      ),
      el("p", { class: "procedencia" }, procedencia()),
    );
    marcarSeleccion();
  }

  function marcarSeleccion() {
    for (const tr of resultado.querySelectorAll("tbody tr")) {
      tr.classList.toggle("seleccionada", tr.dataset.id === seleccion);
      if (tr.dataset.id === seleccion) tr.setAttribute("aria-current", "true");
      else tr.removeAttribute("aria-current");
    }
  }

  function pintarVacio() {
    vaciar(resultado);
    resultado.append(
      el(
        "div",
        { class: "vacio" },
        el("p", {}, vacio),
        el("button", { type: "button", class: "boton boton-sec", onclick: cargar }, "Volver a consultar"),
        el("p", { class: "procedencia" }, procedencia()),
      ),
    );
  }

  function pintarError(error) {
    const conservado = filas.length > 0;
    const detalle = MENSAJE_POR_ESTADO[error.estado] ?? error.message;
    const codigo = error.codigo ?? "ERROR";
    vaciar(estado);
    estado.append(
      el(
        "div",
        { class: "error", role: "alert" },
        el("p", { class: "error-titulo" }, `No se pudo cargar: ${titulo.toLowerCase()}.`),
        el("p", {}, detalle),
        el(
          "p",
          {},
          conservado
            ? "Se conserva la última consulta que sí cargó, atenuada abajo. "
            : "Esta pantalla solo consulta: no se modificó ningún dato. ",
          "Revisa la conexión y vuelve a intentar; si sigue igual, informa el código.",
        ),
        el("p", { class: "codigo" }, `Código: ${codigo}`),
        el("button", { type: "button", class: "boton", onclick: cargar }, "Reintentar"),
      ),
    );
  }

  async function cargar() {
    if (cargando) return;
    cargando = true;
    vaciar(estado);
    const primeraCarga = filas.length === 0 && consultadoEn === null;
    resultado.classList.add("atenuado"); // recarga: la vista anterior queda, atenuada
    const quitarCarga = mostrarCarga(estado, `Cargando ${titulo.toLowerCase()}…`, { esqueleto: primeraCarga });
    try {
      const respuesta = await obtener(endpoint, { signal: senal });
      filas = Array.isArray(respuesta?.datos) ? respuesta.datos : [];
      consultadoEn = new Date().toISOString();
      cerrarDetalle();
      quitarCarga();
      resultado.classList.remove("atenuado");
      if (filas.length === 0) pintarVacio();
      else pintarTabla();
    } catch (error) {
      quitarCarga();
      resultado.classList.remove("atenuado");
      if (senal?.aborted) return; // la persona ya cambió de pantalla
      pintarError(error);
    } finally {
      cargando = false;
    }
  }

  senal?.addEventListener("abort", () => cerrarDetalle());
  cargar();
}
