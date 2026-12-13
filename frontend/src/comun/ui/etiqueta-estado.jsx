// Etiqueta de estado de una entrega (lineamientos, "Etiqueta de estado"): texto completo, no es un
// botón ni un enlace. Observada y Cancelada en alarma; el texto dice el estado, el color no decide.
import { ESTADOS_EN_ALARMA, nombreDeEstado } from "../estados-entrega.js";
import { cn } from "./cn.js";

export function EtiquetaEstado({ estado, texto, className }) {
  const alarma = ESTADOS_EN_ALARMA.has(estado);
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-chip border px-2 py-0.5 text-xs font-semibold whitespace-nowrap",
        alarma ? "border-alarma bg-alarma-fondo text-alarma" : "border-control bg-panel text-tinta",
        className,
      )}
    >
      {texto ?? nombreDeEstado(estado)}
    </span>
  );
}
