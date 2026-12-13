// Grabación de una nota de voz con MediaRecorder (issue #23). El audio queda en memoria del
// navegador hasta enviarse y no se guarda en ningún lado. Se detiene sola a los 60 segundos,
// para no pasar del tamaño que admite la API.
import { useEffect, useRef, useState } from "react";

const MAXIMO_SEGUNDOS = 60;
const TIPOS = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/webm", "audio/mp4"];

export function tipoDeGrabacion(admite = (t) => globalThis.MediaRecorder?.isTypeSupported?.(t)) {
  return TIPOS.find((t) => admite(t)) ?? "";
}

export function usarGrabadora() {
  const disponible = typeof globalThis.MediaRecorder !== "undefined" && !!globalThis.navigator?.mediaDevices?.getUserMedia;
  const [grabando, setGrabando] = useState(false);
  const [segundos, setSegundos] = useState(0);
  const [error, setError] = useState(null);
  const grabadora = useRef(null);
  const partes = useRef([]);
  const reloj = useRef(null);
  const resolver = useRef(null);

  const soltar = () => {
    clearInterval(reloj.current);
    grabadora.current?.stream?.getTracks().forEach((pista) => pista.stop());
    grabadora.current = null;
    setGrabando(false);
  };

  useEffect(() => soltar, []);

  async function iniciar() {
    setError(null);
    try {
      const flujo = await navigator.mediaDevices.getUserMedia({ audio: true });
      const tipo = tipoDeGrabacion();
      const g = new MediaRecorder(flujo, tipo ? { mimeType: tipo } : undefined);
      partes.current = [];
      g.ondataavailable = (e) => e.data.size && partes.current.push(e.data);
      g.onstop = () => {
        const blob = new Blob(partes.current, { type: g.mimeType || tipo || "audio/webm" });
        partes.current = [];
        soltar();
        resolver.current?.(blob.size ? blob : null);
        resolver.current = null;
      };
      grabadora.current = g;
      g.start();
      setSegundos(0);
      setGrabando(true);
      reloj.current = setInterval(() => {
        setSegundos((s) => {
          if (s + 1 >= MAXIMO_SEGUNDOS) g.state === "recording" && g.stop();
          return s + 1;
        });
      }, 1000);
    } catch {
      setError("No pudimos usar el micrófono. Revise el permiso del navegador o escriba su respuesta.");
      soltar();
    }
  }

  function detener() {
    const g = grabadora.current;
    if (!g || g.state !== "recording") return Promise.resolve(null);
    return new Promise((r) => {
      resolver.current = r;
      g.stop();
    });
  }

  return { disponible, grabando, segundos, error, iniciar, detener };
}
