// Nombre de archivo de la geometría de una ciudad: igual que observatorio/geometria.py en la API.
export function nombreDeCiudad(ciudad) {
  return String(ciudad).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/ /g, "-");
}
