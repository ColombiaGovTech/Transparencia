// Campo de formulario (lineamientos, "Campo"): etiqueta persistente, ayuda antes de escribir,
// error con texto, borde de alarma y aria-invalid; ayuda y error enlazados con aria-describedby.
// El marcador de posición nunca reemplaza la etiqueta. 44 px de alto; radio de 3 px.
import { useId } from "react";
import { cn } from "./cn.js";

const claseControl =
  "min-h-11 w-full rounded-campo border border-control bg-panel px-3 text-base text-tinta aria-[invalid=true]:border-alarma";

export function Campo({ etiqueta, ayuda, error, children, className }) {
  const id = useId();
  const idAyuda = ayuda ? `${id}-ayuda` : undefined;
  const idError = error ? `${id}-error` : undefined;
  const describe = [idAyuda, idError].filter(Boolean).join(" ") || undefined;
  return (
    <div className={cn("grid max-w-formulario gap-2", className)}>
      <label htmlFor={id} className="text-sm font-semibold">
        {etiqueta}
      </label>
      {ayuda && (
        <p id={idAyuda} className="m-0 text-xs text-secundario">
          {ayuda}
        </p>
      )}
      {children({ id, "aria-describedby": describe, "aria-invalid": error ? true : undefined })}
      {error && (
        <p id={idError} className="m-0 text-sm text-alarma">
          {error}
        </p>
      )}
    </div>
  );
}

export function Entrada({ className, ...props }) {
  return <input className={cn(claseControl, "read-only:bg-hundido", className)} {...props} />;
}

export function Seleccion({ className, children, ...props }) {
  return (
    <select className={cn(claseControl, "pr-8", className)} {...props}>
      {children}
    </select>
  );
}
