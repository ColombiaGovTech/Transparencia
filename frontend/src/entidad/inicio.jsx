// Inicio del portal (issue #14, CA-1): el nombre de la organización de la sesión y los accesos
// que permite el rol. GET /api/identidad/organizaciones devuelve solo la organización de la
// sesión (política de `organizacion`), con sesión real o simulada. Ningún dato va en el paquete.
import { formatearFechaHora } from "../comun/formato.js";
import { nombreDeRol } from "../comun/roles.js";
import { sesionActual } from "../comun/sesion.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Cargando, ErrorDeCarga, Procedencia } from "../comun/ui/estado.jsx";
import area from "./area.js";
import { Encabezado } from "./encabezado.jsx";

const RUTA = "/api/identidad/organizaciones";

export function accesosDelRol(rol) {
  return area.paginas.filter((p) => p.ruta !== "inicio" && (!p.roles || p.roles.includes(rol)));
}

export default function Inicio() {
  const sesion = sesionActual();
  const { estado, datos, error, consultadoEn, recargar } = usarConsulta(RUTA);
  const organizacion = datos?.datos?.[0];

  return (
    <section aria-labelledby="titulo-pagina">
      {!datos || estado === "error" ? <Encabezado titulo="Inicio" /> : <Encabezado titulo={organizacion?.nombre ?? "Organización sin nombre registrado"} />}
      {estado === "cargando" && !datos && <Cargando mensaje="Cargando su organización…" />}
      {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} />}
      {datos && estado !== "error" && (
        <>
          <p className="text-secundario">
            {sesion?.nombre} · {nombreDeRol(sesion?.rol)}.
            {sesion?.rol === "consulta" && " Este rol consulta la información de la organización y no la modifica."}
          </p>
          <h2>Áreas de trabajo</h2>
          <dl className="m-0 border-t border-regla">
            {accesosDelRol(sesion?.rol).map((p) => (
              <div key={p.ruta} className="grid gap-x-6 border-b border-regla py-2 md:grid-cols-[16rem_1fr] md:items-center">
                <dt>
                  <a href={`#/entidad/${p.ruta}`} className="inline-flex min-h-11 items-center font-semibold">
                    {p.titulo}
                  </a>
                </dt>
                <dd className="m-0 text-sm text-secundario">{p.descripcion}</dd>
              </div>
            ))}
          </dl>
          <Procedencia>
            Fuente: API de TRAZA, GET {RUTA}. Datos ficticios. Consultado el {formatearFechaHora(consultadoEn)} (hora de Bogotá).
          </Procedencia>
        </>
      )}
    </section>
  );
}
