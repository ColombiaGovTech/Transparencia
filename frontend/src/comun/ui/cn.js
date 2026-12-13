// Une clases de Tailwind y resuelve choques (la última gana), como en shadcn/ui.
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export const cn = (...entradas) => twMerge(clsx(entradas));
