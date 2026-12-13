// Carga de las capas de zonas de una ciudad: la prioridad (hex400-v1), el IPM y el golpe del sismo
// por zona, y el límite municipal oficial. Los archivos salen del propio sitio, con hash, y se
// piden por ciudad; el observatorio ya pide la prioridad y el límite en su página, así que tiene
// su propio gancho solo para los valores nuevos.
import { useEffect, useState } from "react";
import { nombreDeCiudad } from "../observatorio/ciudades.js";

const DATOS = import.meta.glob("./capas-dane/{cali,pereira,manizales}.json", { query: "?url", import: "default", eager: true });
const PRIORIDAD = import.meta.glob("./prioridad/*.geojson", { query: "?url", import: "default", eager: true });
const LIMITES = import.meta.glob("./limites/*.geojson", { query: "?url", import: "default", eager: true });

function usarArchivo(urls, carpeta, extension, ciudad) {
  const [estado, setEstado] = useState({ valor: null, error: false, para: null });
  useEffect(() => {
    setEstado({ valor: null, error: false, para: null });
    const url = ciudad && urls[`./${carpeta}/${nombreDeCiudad(ciudad)}.${extension}`];
    if (!url) return undefined;
    let vigente = true;
    fetch(url)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((v) => vigente && setEstado({ valor: v, error: false, para: ciudad }))
      .catch(() => vigente && setEstado({ valor: null, error: true, para: null }));
    return () => {
      vigente = false;
    };
  }, [urls, carpeta, extension, ciudad]);
  return estado;
}

// IPM y golpe del sismo por zona: { metodo_version, corte, ciudad, zonas: { "CAL-H-0001": { ipm, golpe } } }.
export function usarDatosDeCapas(ciudad) {
  const { valor, error } = usarArchivo(DATOS, "capas-dane", "json", ciudad);
  return { datos: valor, error };
}

export function usarZonasDeCiudad(ciudad) {
  const prioridad = usarArchivo(PRIORIDAD, "prioridad", "geojson", ciudad);
  const limite = usarArchivo(LIMITES, "limites", "geojson", ciudad);
  const { datos, error } = usarDatosDeCapas(ciudad);
  // `ciudad` es la de las zonas ya cargadas, no la pedida: al cambiar de ciudad el mapa no debe
  // creer que ya tiene las zonas nuevas mientras todavía muestra las anteriores.
  return { ciudad: prioridad.para, prioridad: prioridad.valor, limite: limite.valor, datos, error: prioridad.error || error };
}
