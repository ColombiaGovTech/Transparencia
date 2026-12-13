// Comprueba que la interfaz alcanza la API y muestra su respuesta. Carril 4.
// Lee solo rutas públicas (/api/health y /api/hello), sin credenciales ni sesión.
import { API_BASE_URL, ENTORNO } from "../comun/entorno.js";
import { formatearFechaHora, SIN_DATO } from "../comun/formato.js";
import { usarConsulta } from "../comun/usar-consulta.js";
import { cn } from "../comun/ui/cn.js";
import { Cargando, ErrorDeCarga, Procedencia } from "../comun/ui/estado.jsx";

function Fila({ nombre, valor }) {
  const texto = valor === undefined || valor === null || valor === "" ? SIN_DATO : String(valor);
  return (
    <div className="grid grid-cols-[minmax(10rem,30%)_1fr] gap-3 border-b border-regla py-2">
      <dt className="text-sm text-secundario">{nombre}</dt>
      <dd className={cn("m-0 text-sm", texto === SIN_DATO && "text-secundario")}>{texto}</dd>
    </div>
  );
}

export default function EstadoApi() {
  const salud = usarConsulta("/api/health", { publico: true });
  const saludo = usarConsulta("/api/hello", { publico: true });
  const cargando = salud.estado === "cargando" || saludo.estado === "cargando";
  const error = salud.error ?? saludo.error;
  return (
    <section aria-labelledby="titulo-pagina">
      <h1 id="titulo-pagina">Estado de la API</h1>
      <p className="text-secundario">Comprueba que esta interfaz alcanza la API y muestra lo que responde. No lleva datos de personas.</p>
      {cargando && <Cargando mensaje="Consultando la API…" />}
      {error && (
        <ErrorDeCarga
          error={error}
          alReintentar={() => {
            salud.recargar();
            saludo.recargar();
          }}
        />
      )}
      {salud.datos && saludo.datos && (
        <>
          <dl className="m-0 border-t border-regla">
            <Fila nombre="Entorno de la interfaz" valor={ENTORNO} />
            <Fila nombre="Dirección de la API" valor={API_BASE_URL.replace(/^https?:\/\//, "")} />
            <Fila nombre="Estado" valor={salud.datos.status} />
            <Fila nombre="Servicio" valor={salud.datos.service} />
            <Fila nombre="Ambiente de la API" valor={saludo.datos.environment} />
            <Fila nombre="Origen de los datos" valor={salud.datos.datos?.backend} />
            <Fila nombre="Mensaje de la API" valor={saludo.datos.message} />
            <Fila nombre="Funciones activas" valor={JSON.stringify(saludo.datos.features ?? {})} />
          </dl>
          <Procedencia>
            Fuente: API de TRAZA, GET /api/health y GET /api/hello. Consultado el {formatearFechaHora(salud.consultadoEn)} (hora de Bogotá).
          </Procedencia>
        </>
      )}
    </section>
  );
}
