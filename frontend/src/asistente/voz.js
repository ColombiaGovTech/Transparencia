// Voz de salida de Don Dato con la síntesis del navegador (ADR 0015). Nada sale a un proveedor
// de TRAZA: el texto lo lee el navegador. Algunas voces del navegador corren en un servicio
// externo; por eso se prefieren las que corren en el equipo (localService), y las respuestas
// sobre el negocio de la persona (privada) solo se leen con esas.
//
// Funciones puras exportadas para probarlas en Node (scripts/probar-asistente.mjs).

const PREFERIDAS = ["es-co", "es-419", "es-us", "es-mx", "es-es"];
const MAX_PIEZA = 220; // trozos cortos: algunos navegadores cortan las frases largas

export function elegirVoz(voces, { privada = false } = {}) {
  const espanol = (voces ?? []).filter((v) => String(v.lang ?? "").toLowerCase().startsWith("es"));
  const locales = espanol.filter((v) => v.localService);
  const candidatas = privada ? locales : locales.length ? locales : espanol;
  for (const idioma of PREFERIDAS) {
    const v = candidatas.find((x) => String(x.lang).toLowerCase().replace("_", "-") === idioma);
    if (v) return v;
  }
  return candidatas[0] ?? null;
}

export function partirParaHablar(texto, max = MAX_PIEZA) {
  const frases = (String(texto ?? "").trim().match(/[^.!?;:]+[.!?;:]*/g) ?? []).map((f) => f.trim()).filter(Boolean);
  const piezas = [];
  let actual = "";
  for (const f of frases) {
    if (f.length > max) {
      if (actual) piezas.push(actual);
      actual = "";
      for (let i = 0; i < f.length; i += max) piezas.push(f.slice(i, i + max));
      continue;
    }
    if (actual && actual.length + 1 + f.length > max) {
      piezas.push(actual);
      actual = f;
    } else actual = actual ? `${actual} ${f}` : f;
  }
  if (actual) piezas.push(actual);
  return piezas;
}

// Lo que Don Dato dice en voz alta: el título y los párrafos, sin la lista de ofertas ni de entregas.
export function textoHablado(r) {
  return [r?.titulo, ...(r?.parrafos ?? [])].filter(Boolean).join(". ").replace(/\.\./g, ".");
}

export const vozDisponible = () => typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;

// Lee el texto. Llama alEmpezar y alTerminar para mover el avatar. Devuelve false si no pudo leer.
export function leer(texto, { privada = false, alEmpezar, alTerminar } = {}) {
  if (!vozDisponible()) return false;
  const voz = elegirVoz(window.speechSynthesis.getVoices(), { privada });
  if (privada && !voz) return false;
  window.speechSynthesis.cancel();
  const piezas = partirParaHablar(texto);
  if (!piezas.length) return false;
  piezas.forEach((pieza, i) => {
    const u = new SpeechSynthesisUtterance(pieza);
    u.lang = voz?.lang ?? "es-CO";
    if (voz) u.voice = voz;
    u.rate = 1;
    if (i === 0) u.onstart = () => alEmpezar?.();
    if (i === piezas.length - 1) {
      u.onend = () => alTerminar?.();
      u.onerror = () => alTerminar?.();
    }
    window.speechSynthesis.speak(u);
  });
  return true;
}

// Audio de la voz de Don Dato (MP3 de la API). Se reproduce desde la memoria y se libera al terminar.
let sonando = null;

export function reproducir(blob, { alEmpezar, alTerminar } = {}) {
  callar();
  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  const soltar = () => {
    URL.revokeObjectURL(url);
    if (sonando === audio) sonando = null;
    alTerminar?.();
  };
  audio.onplay = () => alEmpezar?.();
  audio.onended = soltar;
  audio.onerror = soltar;
  sonando = audio;
  return audio.play().then(() => true, () => {
    soltar();
    return false;
  });
}

export function callar() {
  try {
    sonando?.pause();
  } catch {
    /* ya terminó */
  }
  sonando = null;
  try {
    window.speechSynthesis?.cancel();
  } catch {
    /* sin voz */
  }
}
