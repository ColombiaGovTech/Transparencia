// Página inicial del observatorio: comprueba que la interfaz alcanza la API y muestra su respuesta.
// Carril 4. Lee solo rutas públicas (/api/health y /api/hello), sin credenciales ni sesión.
import { obtener } from "../comun/api.js";
import { mostrarCarga } from "../comun/carga.js";
import { el, vaciar } from "../comun/dom.js";
import { API_BASE_URL, ENTORNO } from "../comun/entorno.js";
import { formatearFechaHora, SIN_DATO } from "../comun/formato.js";

export const ruta = "estado";
export const titulo = "Estado de la API";
export const endpoint = "/api/health";

function campo(nombre, valor) {
  const texto = valor === undefined || valor === null || valor === "" ? SIN_DATO : String(valor);
  return el("div", { class: "campo" }, el("dt", {}, nombre), el("dd", { class: texto === SIN_DATO ? "sin-dato" : "" }, texto));
}

export function montar(contenedor, { senal }) {
  const estado = el("div", { class: "estado" });
  const resultado = el("div", { class: "resultado" });
  contenedor.append(
    el(
      "section",
      { "aria-labelledby": "titulo-pagina" },
      el("h1", { id: "titulo-pagina" }, titulo),
      el("p", { class: "lead" }, "Comprueba que esta interfaz alcanza la API y muestra lo que responde. No lleva datos de personas."),
      estado,
      resultado,
    ),
  );

  async function cargar() {
    vaciar(estado);
    vaciar(resultado);
    const quitarCarga = mostrarCarga(estado, "Consultando la API…");
    try {
      const [salud, saludo] = await Promise.all([
        obtener("/api/health", { signal: senal, publico: true }),
        obtener("/api/hello", { signal: senal, publico: true }),
      ]);
      quitarCarga();
      resultado.append(
        el(
          "dl",
          { class: "campos" },
          campo("Entorno de la interfaz", ENTORNO),
          campo("Dirección de la API", API_BASE_URL.replace(/^https?:\/\//, "")),
          campo("Estado", salud.status),
          campo("Servicio", salud.service),
          campo("Ambiente de la API", saludo.environment),
          campo("Origen de los datos", salud.datos?.backend),
          campo("Mensaje de la API", saludo.message),
          campo("Funciones activas", JSON.stringify(saludo.features ?? {})),
        ),
        el(
          "p",
          { class: "procedencia" },
          `Fuente: API de TRAZA, GET /api/health y GET /api/hello. Consultado el ${formatearFechaHora(new Date().toISOString())} (hora de Bogotá).`,
        ),
      );
    } catch (error) {
      quitarCarga();
      if (senal?.aborted) return; // la persona ya cambió de pantalla
      estado.append(
        el(
          "div",
          { class: "error", role: "alert" },
          el("p", { class: "error-titulo" }, "No se pudo consultar la API."),
          el("p", {}, `${API_BASE_URL}: ${error.message}`),
          el("p", { class: "codigo" }, `Código: ${error.codigo ?? "ERROR"}`),
          el("button", { type: "button", class: "boton", onclick: cargar }, "Reintentar"),
        ),
      );
    }
  }

  cargar();
}
