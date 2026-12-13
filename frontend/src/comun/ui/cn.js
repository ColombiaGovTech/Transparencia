// Une clases de Tailwind y resuelve choques (la última gana), como en shadcn/ui. tailwind-merge
// conoce aquí los radios y la sombra del tema de TRAZA, que no son los de Tailwind por defecto.
import { clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      radius: ["campo", "chip", "panel", "pildora"],
      shadow: ["panel"],
    },
  },
});

export const cn = (...entradas) => twMerge(clsx(entradas));
