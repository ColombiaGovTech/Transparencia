// Pruebas de Don Dato en Node (ADR 0015): dónde aparece, qué voz elige y cómo parte el texto.
import { test } from "node:test";
import assert from "node:assert/strict";
import { dondeAparece } from "../src/asistente/cliente.js";
import { elegirVoz, partirParaHablar, textoHablado } from "../src/asistente/voz.js";

test("aparece para el negocio afectado y la ciudadanía, nunca para el entregador ni la entidad", () => {
  assert.deepEqual(dondeAparece("observatorio", "cifras"), { pantalla: "observatorio/cifras", publico: true });
  assert.deepEqual(dondeAparece("registro", "chat"), { pantalla: "registro/chat", publico: true });
  assert.deepEqual(dondeAparece("comerciante", "mi-registro"), { pantalla: "comerciante/mi-registro", publico: false });
  assert.equal(dondeAparece("entregador", "mis-entregas"), null);
  assert.equal(dondeAparece("entidad", "jornadas"), null);
  assert.equal(dondeAparece("observatorio", undefined), null);
});

const voces = [
  { lang: "en-US", localService: true, name: "en" },
  { lang: "es-ES", localService: false, name: "remota" },
  { lang: "es-MX", localService: true, name: "local-mx" },
];

test("prefiere voces locales en español", () => {
  assert.equal(elegirVoz(voces).name, "local-mx");
});

test("una respuesta privada nunca usa una voz remota", () => {
  assert.equal(elegirVoz(voces.filter((v) => v.name !== "local-mx"), { privada: true }), null);
  assert.equal(elegirVoz(voces.filter((v) => v.name !== "local-mx")).name, "remota");
});

test("parte el texto sin cortar frases cortas y sin perder nada", () => {
  const texto = "Primera frase. Segunda frase, un poco más larga. Tercera.";
  assert.deepEqual(partirParaHablar(texto, 40), ["Primera frase.", "Segunda frase, un poco más larga.", "Tercera."]);
  assert.equal(partirParaHablar("a".repeat(500), 220).join(""), "a".repeat(500));
});

test("lo hablado es el título y los párrafos", () => {
  assert.equal(textoHablado({ titulo: "Su QR", parrafos: ["Uno.", "Dos."] }), "Su QR. Uno.. Dos.".replace(/\.\./g, "."));
});
