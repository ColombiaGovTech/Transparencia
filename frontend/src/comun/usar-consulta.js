// Consulta a la API desde un componente: estado, datos, error y la hora de la consulta.
// Cancela al desmontar (la persona cambió de pantalla) y conserva los datos anteriores mientras
// recarga. `ruta` null no consulta (por ejemplo, mientras no se escoge una jornada).
import { useCallback, useEffect, useRef, useState } from "react";
import { obtener } from "./api.js";

export function usarConsulta(ruta, { publico = false } = {}) {
  const [estado, setEstado] = useState(ruta ? "cargando" : "inactivo");
  const [datos, setDatos] = useState(null);
  const [error, setError] = useState(null);
  const [consultadoEn, setConsultadoEn] = useState(null);
  const control = useRef(null);

  const cargar = useCallback(async () => {
    if (!ruta) return;
    control.current?.abort();
    const actual = new AbortController();
    control.current = actual;
    setEstado("cargando");
    setError(null);
    try {
      const respuesta = await obtener(ruta, { signal: actual.signal, publico });
      if (actual.signal.aborted) return;
      setDatos(respuesta);
      setConsultadoEn(new Date().toISOString());
      setEstado("listo");
    } catch (e) {
      if (actual.signal.aborted) return;
      setError(e);
      setEstado("error");
    }
  }, [ruta, publico]);

  useEffect(() => {
    cargar();
    return () => control.current?.abort();
  }, [cargar]);

  return { estado, datos, error, consultadoEn, recargar: cargar };
}
