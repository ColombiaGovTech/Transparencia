// Exportación de lo que se está viendo: CSV de la ciudad elegida, del mismo corte y con la misma
// supresión que la pantalla (paso C7). Solo copia lo que la API ya publicó y la capa pública de
// prioridad; no suma celdas ni deduce cifras protegidas. Sin React, para probarlo en Node.
import { DIMENSIONES, METRICAS, PASOS_DEL_EMBUDO, rotuloDeCategoria, textoDeCifra } from "./cifras-datos.js";

const SEPARADOR = ";"; // el que abre bien la hoja de cálculo en español

function celda(valor) {
  const texto = String(valor ?? "");
  return /[";\n]/.test(texto) ? `"${texto.replace(/"/g, '""')}"` : texto;
}

const fila = (valores) => valores.map(celda).join(SEPARADOR);

// Una cifra exportada: el número tal cual, o el rótulo de la pantalla si está protegida.
const valorDe = (v) => (typeof v === "number" ? v : textoDeCifra(v));

export function csvDeLaVista({ corte, ciudad, total, zonas, prioridad, fichaPrioridad }) {
  const lineas = [
    fila(["TRAZA · observatorio público · datos ficticios"]),
    fila(["Ciudad", ciudad]),
    fila(["Corte", corte?.generado_en ?? "sin dato"]),
    fila(["Mínimo de personas por cifra", corte?.k ?? "sin dato"]),
    fila(["Geometría de las zonas", corte?.geometria ?? "sin dato"]),
    "",
    fila(["Totales de la ciudad"]),
    fila(["Cifra", "Valor"]),
    ...METRICAS.map((m) => fila([m.titulo, valorDe(total?.[m.clave])])),
    "",
    fila(["Embudo de la ciudad (personas distintas)"]),
    fila(["Paso", "Valor"]),
    ...PASOS_DEL_EMBUDO.map((p) => fila([p.titulo, p.clave ? valorDe(total?.[p.clave]) : "sin dato"])),
    ...DIMENSIONES.flatMap((d) => [
      "",
      fila([`${d.pregunta}: ${d.detalle.toLowerCase()}`]),
      fila(["Categoría", "Entregas"]),
      ...(total?.desgloses?.[d.clave] ?? []).map((f) => fila([rotuloDeCategoria(d.clave, f.categoria), valorDe(f.valor)])),
    ]),
    "",
    fila(["Cifras por zona"]),
    fila(["Zona", ...METRICAS.map((m) => m.titulo)]),
    ...(zonas ?? []).map((z) => fila([z.zona_codigo, ...METRICAS.map((m) => valorDe(z[m.clave]))])),
  ];
  if (prioridad?.features?.length) {
    lineas.push(
      "",
      fila([`Prioridad territorial con datos públicos (versión ${fichaPrioridad?.metodo_version ?? "sin dato"}, corte ${fichaPrioridad?.corte ?? "sin dato"}, hexágonos de 400 m de radio)`]),
      fila(["Fuente", fichaPrioridad?.fuentes_por_ciudad?.[ciudad] ?? "sin dato"]),
      fila(["Zona", "Comuna", "Prioridad", "Puntaje", "Unidades económicas en el visor del CNUE 2021", "Afectación"]),
      ...prioridad.features.map(({ properties: p }) =>
        fila([p.zona, p.comuna, p.prioridad, String(p.puntaje).replace(".", ","), p.negocios_estimados ?? "menos de 5 o sin dato", p.afectacion]),
      ),
    );
  }
  return "﻿" + lineas.join("\r\n") + "\r\n"; // BOM: la hoja de cálculo lee bien las tildes
}

export function nombreDeArchivo(ciudad, corte) {
  const fecha = String(corte?.generado_en ?? "").slice(0, 10) || "sin-fecha";
  const limpio = String(ciudad).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/ /g, "-");
  return `traza-observatorio-${limpio}-${fecha}.csv`;
}
