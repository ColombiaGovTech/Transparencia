// Inicio del portal (issue #14, CA-1): el nombre de la organización de la sesión y los accesos
// que permite el rol. GET /api/identidad/organizaciones devuelve solo la organización de la
// sesión (política de `organizacion`), con sesión real o simulada. Ningún dato va en el paquete.
import { formatearFecha, formatearFechaHora, formatearNumero, SIN_DATO } from "../comun/formato.js";
import { claveDeEstado } from "../comun/estados-entrega.js";
import { nombreDeRol } from "../comun/roles.js";
import { sesionActual } from "../comun/sesion.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Cargando, ErrorDeCarga, Procedencia } from "../comun/ui/estado.jsx";
import area from "./area.js";
import { Encabezado } from "./encabezado.jsx";
import { FOTOS } from "../comun/fotos.js";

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
      {!datos || estado === "error" ? <Encabezado titulo="Inicio" foto={FOTOS.pereiraPlazaBolivar} /> : <Encabezado titulo={organizacion?.nombre ?? "Organización sin nombre registrado"} foto={FOTOS.pereiraPlazaBolivar} />}
      {estado === "cargando" && !datos && <Cargando mensaje="Cargando su organización…" />}
      {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} />}
      {datos && estado !== "error" && (
        <>
          <p className="text-secundario">
            {sesion?.nombre} · {nombreDeRol(sesion?.rol)}.
            {sesion?.rol === "consulta" && " Este rol consulta la información de la organización y no la modifica."}
          </p>
          <Atencion rol={sesion?.rol} />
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

// Lo que pide atención hoy, con las mismas rutas que ya usan Entregas, Jornadas y Coincidencias.
// Si una consulta falla o el rol no la tiene, su cifra dice "sin dato": nunca un cero inventado.
const RUTAS_ATENCION = {
  entregas: "/api/entregas/entregas?incluir_anuladas=true",
  jornadas: "/api/entregas/jornadas",
  senales: "/api/conciliacion/senales-registro-ciudadano",
};

function hoyBogota() {
  const f = new Date(Date.now() - 5 * 60 * 60 * 1000);
  return f.toISOString().slice(0, 10);
}

function Atencion({ rol }) {
  const entregas = usarConsulta(RUTAS_ATENCION.entregas);
  const jornadas = usarConsulta(RUTAS_ATENCION.jornadas);
  const senales = usarConsulta(RUTAS_ATENCION.senales);
  const listaE = entregas.datos?.datos;
  const listaJ = jornadas.datos?.datos;
  const listaS = senales.datos?.datos;
  const hoy = hoyBogota();

  const contar = (lista, f) => (Array.isArray(lista) ? lista.filter(f).length : null);
  const observadas = contar(listaE, (e) => ["observada", "cancelada"].includes(claveDeEstado(e)));
  const reportadas = contar(listaE, (e) => claveDeEstado(e) === "reportada");
  const proximas = Array.isArray(listaJ)
    ? listaJ.filter((j) => !j.anulado_en && String(j.fecha) >= hoy).sort((a, b) => String(a.fecha).localeCompare(String(b.fecha)))
    : null;
  const porRevisar = Array.isArray(listaS) ? listaS.length : null;
  const cifra = (n, consulta) => (consulta.estado === "cargando" && n == null ? "…" : n == null ? SIN_DATO : formatearNumero(n));

  const filas = [
    { titulo: "Entregas observadas o canceladas", valor: cifra(observadas, entregas), destino: "entregas", accion: "Revisar entregas" },
    { titulo: "Reportadas sin confirmar", valor: cifra(reportadas, entregas), destino: "mapa-operativo", accion: "Ver mapa operativo" },
    { titulo: "Señales de registros ciudadanos", valor: cifra(porRevisar, senales), destino: "coincidencias", accion: "Revisar coincidencias" },
    { titulo: "Jornadas desde hoy", valor: cifra(proximas?.length ?? null, jornadas), destino: "jornadas", accion: "Ver jornadas" },
  ];

  return (
    <section aria-labelledby="titulo-atencion" className="mb-8">
      <h2 id="titulo-atencion" className="mt-6">Para revisar</h2>
      <dl className="m-0 grid border-t-2 border-b border-t-cielo border-b-regla sm:grid-cols-2 lg:grid-cols-4">
        {filas.map((f, i) => (
          <div key={f.titulo} className={"grid content-between gap-2 border-regla py-3 sm:px-4 " + (i > 0 ? "max-sm:border-t sm:border-l" : "")}>
            <dt className="text-sm text-secundario">{f.titulo}</dt>
            <dd className="m-0 flex flex-wrap items-baseline gap-x-3">
              <span className="cifras text-lg font-semibold">{f.valor}</span>
              <a href={`#/entidad/${f.destino}`} className="inline-flex min-h-11 items-center text-sm text-cielo-tinta">
                {f.accion}
              </a>
            </dd>
          </div>
        ))}
      </dl>
      {proximas && proximas.length > 0 && (
        <>
          <h3 className="mt-6 mb-2 text-base font-semibold">Próximas jornadas</h3>
          <ul className="m-0 list-none border-t border-regla p-0">
            {proximas.slice(0, 3).map((j) => (
              <li key={j.id} className="flex flex-wrap items-center gap-3 border-b border-regla py-2 text-sm">
                <span className="cifras rounded-pildora border border-cielo bg-cielo-fondo px-2.5 py-0.5 text-xs">{formatearFecha(j.fecha)}</span>
                <span className="font-semibold">{j.nombre}</span>
                <span className="text-secundario">{j.zona_codigo}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {rol === "consulta" && <p className="mt-3 text-sm text-secundario">Este rol consulta estas cifras; las acciones las hacen el analista o el administrador.</p>}
      <Procedencia>
        Fuente: API de TRAZA, GET {RUTAS_ATENCION.entregas}, {RUTAS_ATENCION.jornadas} y {RUTAS_ATENCION.senales}. Datos ficticios. Entregas consultadas el {formatearFechaHora(entregas.consultadoEn)}, jornadas el {formatearFechaHora(jornadas.consultadoEn)} y señales el {formatearFechaHora(senales.consultadoEn)} (hora de Bogotá). Cancelada es una entrega anulada con motivo.
      </Procedencia>
    </section>
  );
}
