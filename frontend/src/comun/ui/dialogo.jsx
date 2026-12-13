// Diálogo sobre Radix (patrón de shadcn/ui): atrapa el foco, se cierra con Esc o con su botón y
// devuelve el foco al control que lo abrió (lineamientos, "Accesibilidad"). En celular ocupa el
// ancho y sube desde abajo; en escritorio es un panel lateral. Sin sombra: la interfaz privada es plana.
import * as Radix from "@radix-ui/react-dialog";
import { cn } from "./cn.js";

export const Dialogo = Radix.Root;
export const AbrirDialogo = Radix.Trigger;

export function ContenidoDeDialogo({ titulo, descripcion, children, className, origen }) {
  return (
    <Radix.Portal>
      <Radix.Overlay className="fixed inset-0 z-40 bg-tinta/40" />
      <Radix.Content
        onCloseAutoFocus={(e) => {
          // Sin disparador de Radix (diálogo controlado), el foco vuelve al control que lo abrió.
          if (origen?.current) {
            e.preventDefault();
            origen.current.focus();
          }
        }}
        className={cn(
          "fixed inset-x-0 bottom-0 z-50 max-h-[85vh] overflow-y-auto border-t border-tinta bg-panel p-6",
          "md:inset-y-0 md:right-0 md:left-auto md:max-h-none md:w-[32rem] md:border-t-0 md:border-l",
          className,
        )}
      >
        <div className="mb-4 flex items-start justify-between gap-4">
          <div>
            <Radix.Title className="m-0 text-lg font-semibold">{titulo}</Radix.Title>
            {descripcion ? (
              <Radix.Description className="m-0 mt-1 text-xs text-secundario">{descripcion}</Radix.Description>
            ) : (
              <Radix.Description className="sr-only">Detalle del registro</Radix.Description>
            )}
          </div>
          <Radix.Close className="min-h-11 rounded-pildora border border-control px-4 text-sm font-semibold hover:bg-hundido cursor-pointer">
            Cerrar
          </Radix.Close>
        </div>
        {children}
      </Radix.Content>
    </Radix.Portal>
  );
}
