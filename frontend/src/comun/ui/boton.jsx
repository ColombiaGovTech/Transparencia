// Botón de TRAZA sobre el patrón de shadcn/ui, con los tokens del tema (lineamientos, "Botón").
// Una acción principal por pantalla; píldora; 44 px de alto; foco de 3 px separado 3 px.
// "Enviando" conserva el ancho y evita el doble envío: `enviando` deshabilita y cambia el texto.
import { Slot } from "@radix-ui/react-slot";
import { cva } from "class-variance-authority";
import { cn } from "./cn.js";

export const variantesDeBoton = cva(
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-pildora border px-5 text-sm font-semibold no-underline transition-[background-color,border-color,color,transform] duration-150 ease-salida motion-safe:active:scale-[0.97] cursor-pointer disabled:cursor-not-allowed disabled:border-regla disabled:bg-hundido disabled:text-secundario",
  {
    variants: {
      variante: {
        principal: "border-marca bg-marca text-inverso hover:border-marca-hover hover:bg-marca-hover active:bg-marca-activa",
        secundario: "border-control bg-panel text-tinta hover:bg-hundido",
        alarma: "border-alarma bg-panel text-alarma hover:bg-alarma-fondo",
        franja: "border-inverso bg-transparent text-inverso hover:bg-inverso hover:text-tinta",
        texto: "border-transparent bg-transparent px-2 text-tinta underline hover:bg-hundido",
      },
    },
    defaultVariants: { variante: "principal" },
  },
);

export function Boton({ className, variante, asChild = false, enviando = false, children, type, ...props }) {
  const Comp = asChild ? Slot : "button";
  return (
    <Comp
      className={cn(variantesDeBoton({ variante }), className)}
      type={asChild ? undefined : (type ?? "button")}
      aria-busy={enviando || undefined}
      disabled={asChild ? undefined : props.disabled || enviando}
      {...props}
    >
      {children}
    </Comp>
  );
}
