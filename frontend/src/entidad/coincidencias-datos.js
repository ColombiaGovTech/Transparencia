// Motivos de una coincidencia en palabras, para la pantalla de revisión (paso B4.3).
// La API (conciliacion/contrato.py, _motivos_de) entrega cada motivo como objeto con campo,
// similitud y aporte, y a veces un texto escrito. Sin React, para probarlo en Node.
const CAMPOS = {
  documento: "mismo documento",
  telefono: "mismo teléfono",
  nombre_negocio: "nombre del local",
  representante: "nombre de quien representa",
  direccion: "dirección",
  ubicacion: "ubicación cercana",
  identificador_fuente: "mismo identificador de la fuente",
  telefono_y_local: "mismo teléfono y mismo local",
};

function porcentaje(similitud) {
  const n = Number(similitud);
  return Number.isFinite(n) ? `${Math.round(n * 100)} %` : null;
}

export function motivoLegible(motivo) {
  if (motivo == null) return null;
  if (typeof motivo === "string") return motivo;
  if (motivo.texto) return motivo.texto;
  const nombre = CAMPOS[motivo.campo] ?? motivo.campo ?? "campo sin nombre";
  if (motivo.campo === "ubicacion" && motivo.distancia_m != null) return `${nombre} (${Math.round(motivo.distancia_m)} m)`;
  const similitud = porcentaje(motivo.similitud);
  return similitud && Number(motivo.similitud) < 1 ? `${nombre} (${similitud} parecido)` : nombre;
}

// Solo los motivos que aportan al puntaje, en el orden que entrega la API.
export function motivosLegibles(motivos) {
  return (motivos ?? [])
    .filter((m) => typeof m === "string" || m?.texto || Number(m?.aporte) > 0)
    .map(motivoLegible)
    .filter(Boolean);
}
