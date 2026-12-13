// Tarjetas de estado de una consulta (lineamientos, "Componentes y estados"): cargando, vacío,
// error, sin conexión y aviso. El aviso usa regla horizontal arriba, nunca barra a la izquierda.
import { useEffect, useState } from "react";
import { Boton } from "./boton.jsx";
import { cn } from "./cn.js";

export const SIN_CONEXION = "No pudimos conectar con el servidor. Intente de nuevo."; // #14 CL-7

// Aparece si la espera pasa de 300 ms; a los 8 s dice que sigue cargando. Con reducción de
// movimiento el círculo queda fijo (la hoja global anula la animación).
export function Cargando({ mensaje }) {
  const [visible, setVisible] = useState(false);
  const [segundos, setSegundos] = useState(0);
  useEffect(() => {
    const aparecer = setTimeout(() => setVisible(true), 300);
    const reloj = setInterval(() => setSegundos((s) => s + 1), 1000);
    return () => {
      clearTimeout(aparecer);
      clearInterval(reloj);
    };
  }, []);
  return (
    <div role="status" className={cn("flex items-center gap-3 py-4 text-sm text-secundario", !visible && "invisible")}>
      <span aria-hidden="true" className="size-5 animate-spin rounded-pildora border-2 border-regla border-t-tinta" />
      <span>{segundos >= 8 ? `${mensaje} Sigue cargando: la consulta es grande o la conexión es lenta.` : mensaje}</span>
    </div>
  );
}

export function Vacio({ children, accion }) {
  return (
    <div role="status" className="border-t border-regla py-6">
      <p className="m-0 mb-4">{children}</p>
      {accion}
    </div>
  );
}

// Error de una consulta. Sin respuesta del servidor: el texto fijado del #14 (CL-7), sin código
// ni detalle técnico. Con respuesta: qué pasó en palabras, y Reintentar.
export function ErrorDeCarga({ error, alReintentar, conservado = false }) {
  const sinRespuesta = !error?.estado;
  const texto = sinRespuesta
    ? SIN_CONEXION
    : error.estado === 403
      ? "Su rol no tiene permiso para ver esta información."
      : error.estado === 404
        ? "No se encontró lo que pidió."
        : "El servidor no pudo responder. Intente de nuevo.";
  return (
    <div role="alert" className="border-t-2 border-alarma bg-alarma-fondo px-4 py-4">
      <p className="m-0 font-semibold text-alarma">{texto}</p>
      {conservado && <p className="m-0 mt-1 text-sm">Se conserva la última consulta que sí cargó, atenuada abajo.</p>}
      <Boton className="mt-3" onClick={alReintentar}>
        Reintentar
      </Boton>
    </div>
  );
}

export function Aviso({ titulo, children, tono = "neutral", rol = "status" }) {
  return (
    <div role={rol} className={cn("my-4 border-t py-3", tono === "alarma" ? "border-alarma" : "border-tinta")}>
      {titulo && <p className={cn("m-0 font-semibold", tono === "alarma" && "text-alarma")}>{titulo}</p>}
      {children && <div className="text-sm">{children}</div>}
    </div>
  );
}

export function Procedencia({ children }) {
  return <p className="mt-3 text-xs text-secundario">{children}</p>;
}
