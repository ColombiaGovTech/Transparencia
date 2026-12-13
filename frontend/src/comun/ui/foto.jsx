// Fotografía real con su pie (lineamientos, "Fotografía"): qué, dónde, autor y licencia, con
// enlace a la página de origen y a la licencia, y la indicación de que fue adaptada (reducida y
// recortada), como piden las licencias CC BY y CC BY-SA. Las fotos salen de comun/fotos.js.
// - `proporcion`: clase de Tailwind con el aspecto del recuadro (por defecto 16/9).
// - `prioridad`: la foto que se ve al abrir la pantalla se pide de una vez; las demás, diferidas.
// - `tamanos`: atributo `sizes`, para que el celular reciba la de 800 px.
// La imagen aparece con un fundido corto cuando termina de cargar; con reducción de movimiento
// la regla global de estilos.css lo anula.
import { useEffect, useRef, useState } from "react";
import { cn } from "./cn.js";

export function Foto({ foto, proporcion = "aspect-[16/9]", prioridad = false, tamanos = "(min-width: 48rem) 50vw, 100vw", className, pieClassName }) {
  const img = useRef(null);
  const [cargada, setCargada] = useState(false);

  // Una imagen que ya estaba en caché puede terminar antes de que React conecte onLoad.
  useEffect(() => {
    if (img.current?.complete) setCargada(true);
  }, []);

  return (
    <figure className={cn("m-0", className)}>
      <div className={cn("foto-marco relative overflow-hidden rounded-chip bg-cielo-fondo", proporcion)}>
        <img
          ref={img}
          src={foto.src}
          srcSet={`${foto.srcPequena} 800w, ${foto.src} 1600w`}
          sizes={tamanos}
          alt={foto.alt}
          loading={prioridad ? "eager" : "lazy"}
          fetchPriority={prioridad ? "high" : undefined}
          decoding="async"
          onLoad={() => setCargada(true)}
          style={foto.posicion ? { objectPosition: foto.posicion } : undefined}
          className={cn("foto-imagen absolute inset-0 size-full object-cover", cargada && "foto-cargada")}
        />
      </div>
      <figcaption className={cn("mt-2 text-xs text-secundario", pieClassName)}>
        {foto.que}, {foto.donde}. Foto:{" "}
        {foto.titulo && <>“{foto.titulo}”, </>}
        <a href={foto.origen} target="_blank" rel="noreferrer" className="text-secundario">
          {foto.autor}
        </a>
        ,{" "}
        <a href={foto.licenciaUrl} target="_blank" rel="noreferrer license" className="text-secundario">
          {foto.licencia}
        </a>
        , adaptada.
      </figcaption>
    </figure>
  );
}
