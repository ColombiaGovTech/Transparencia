// Agrupa los registros de ayuda por archivo de origen, para la pantalla de importaciones.
// Sin React, para probarlo en Node (scripts/probar-entidad.mjs).
export function agruparPorArchivo(filas) {
  const grupos = new Map();
  for (const f of filas ?? []) {
    const clave = f.archivo_origen || "Sin archivo de origen";
    const g = grupos.get(clave) ?? { archivo: clave, registros: 0, anulados: 0, ultimo: null };
    g.registros += 1;
    if (f.anulado_en) g.anulados += 1;
    if (f.creado_en && (!g.ultimo || f.creado_en > g.ultimo)) g.ultimo = f.creado_en;
    grupos.set(clave, g);
  }
  return [...grupos.values()].sort((a, b) => String(b.ultimo ?? "").localeCompare(String(a.ultimo ?? "")));
}

// Contrato con la API de ingesta (src/app/modulos/ingesta/rutas.py). La vista previa no guarda
// nada; la importación guarda con el mapeo que la persona dejó.
export const RUTA_PREVIA = "/api/ingesta/previsualizaciones";
export const RUTA_IMPORTAR = "/api/ingesta/importaciones";
export const CERTEZA_MAXIMA = 0.9;

// Los mismos campos destino de la API (ingesta/mapeo.py, CAMPOS_DESTINO), con su rótulo.
export const CAMPOS_DESTINO = [
  { nombre: "tipo_documento", rotulo: "Tipo de documento" },
  { nombre: "documento", rotulo: "Documento de identidad" },
  { nombre: "nombre_beneficiario", rotulo: "Nombre del beneficiario" },
  { nombre: "nombre_negocio", rotulo: "Nombre del negocio" },
  { nombre: "telefono", rotulo: "Teléfono" },
  { nombre: "correo", rotulo: "Correo electrónico" },
  { nombre: "ciudad", rotulo: "Ciudad" },
  { nombre: "direccion", rotulo: "Dirección" },
  { nombre: "tipo_apoyo", rotulo: "Tipo de apoyo" },
  { nombre: "descripcion", rotulo: "Descripción" },
  { nombre: "monto_cop", rotulo: "Monto en pesos" },
  { nombre: "fecha", rotulo: "Fecha de entrega" },
  { nombre: "estado_entrega", rotulo: "Estado de la entrega" },
];

// El rótulo legible de un campo destino; si no se conoce, el nombre tal cual.
export function rotuloDelCampo(nombre) {
  return CAMPOS_DESTINO.find((c) => c.nombre === nombre)?.rotulo ?? nombre;
}

// El mapeo propuesto por la API llega como lista por columna; la pantalla lo edita por número de columna.
export function mapeoInicial(previa) {
  const mapeo = {};
  for (const a of previa?.mapeo ?? []) mapeo[String(a.columna)] = a.campo || "";
  return mapeo;
}

// Lo que se envía: {columna: campo o null}. Una columna sin mapear va como null.
export function cuerpoDelMapeo(mapeo) {
  const cuerpo = {};
  for (const [columna, campo] of Object.entries(mapeo ?? {})) cuerpo[columna] = campo || null;
  return JSON.stringify(cuerpo);
}

// La certeza de la fuente va de 0 al máximo que acepta la API; la coma decimal se acepta.
export function certezaAcotada(valor, maximo = CERTEZA_MAXIMA) {
  const n = Number(String(valor ?? "").replace(",", "."));
  if (!Number.isFinite(n)) return 0;
  return Math.min(maximo, Math.max(0, n));
}

// Los campos del formulario que comparten la vista previa y la importación.
export function camposDelEnvio({ archivo, hoja, mapeo, certeza }) {
  const campos = [["archivo", archivo]];
  if (hoja) campos.push(["hoja", hoja]);
  if (mapeo && Object.keys(mapeo).length > 0) campos.push(["mapeo", cuerpoDelMapeo(mapeo)]);
  if (certeza !== undefined) campos.push(["certeza_fuente", String(certezaAcotada(certeza))]);
  return campos;
}
