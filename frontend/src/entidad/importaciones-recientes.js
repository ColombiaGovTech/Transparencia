// Importaciones guardadas en esta pestaña, para elegirlas en Coincidencias sin copiar su código.
// La API no ofrece hoy una lista de importaciones; esto solo recuerda las que esta sesión creó y
// se pierde al cerrar la pestaña, como la sesión simulada.
const LLAVE = "traza.importaciones-recientes";

export function importacionesRecientes() {
  try {
    const lista = JSON.parse(sessionStorage.getItem(LLAVE) ?? "[]");
    return Array.isArray(lista) ? lista : [];
  } catch {
    return [];
  }
}

export function recordarImportacion({ id, archivo, filas }) {
  if (!id) return;
  try {
    const lista = importacionesRecientes().filter((i) => i.id !== id);
    lista.unshift({ id, archivo: archivo ?? null, filas: filas ?? null, en: new Date().toISOString() });
    sessionStorage.setItem(LLAVE, JSON.stringify(lista.slice(0, 20)));
  } catch {
    /* sin almacenamiento: Coincidencias pedirá el código */
  }
}
