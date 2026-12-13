// Catálogo de oferta (ADR 0016): ofertas reales de apoyo a comerciantes afectados por el sismo, con
// entidad, lugar, tipo de apoyo, requisitos y fuente. Filtros con total y Limpiar filtros.
import { useMemo, useState } from "react";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { formatearFecha, formatearNumero } from "../comun/formato.js";
import { Detalle, Tarjeta, usarDetalle } from "./comun.jsx";

const VACIO = { foco: "", ciudad: "", nivel: "", texto: "" };

function ruta(f) {
  const q = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
  const texto = q.toString();
  return `/api/oferta/ofertas${texto ? `?${texto}` : ""}`;
}

export default function Catalogo() {
  const [borrador, setBorrador] = useState(VACIO);
  const [filtros, setFiltros] = useState(VACIO);
  const { estado, datos, error, recargar } = usarConsulta(useMemo(() => ruta(filtros), [filtros]), { publico: true });
  const detalle = usarDetalle();
  const hayFiltros = Object.values(filtros).some(Boolean);
  const cambiar = (campo) => (e) => setBorrador((b) => ({ ...b, [campo]: e.target.value }));

  return (
    <div>
      <p className="m-0 mb-2 text-xs font-semibold uppercase tracking-widest text-secundario">Oferta institucional</p>
      <h1>Apoyos abiertos para negocios afectados</h1>
      <p className="mt-0 max-w-[48rem] text-secundario">
        Créditos, apoyos en dinero, lugares para vender y alivios que ofrecen el Gobierno, las gobernaciones, las
        alcaldías y otras organizaciones. Cada oferta lleva su fuente y la fecha en que se consultó.
      </p>

      <form
        className="of-filtros mt-8"
        onSubmit={(e) => {
          e.preventDefault();
          setFiltros(borrador);
        }}
      >
        <Campo etiqueta="Tipo de apoyo">
          {(p) => (
            <Seleccion {...p} value={borrador.foco} onChange={cambiar("foco")}>
              <option value="">Todos</option>
              {datos && Object.entries(datos.focos).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Ciudad">
          {(p) => (
            <Seleccion {...p} value={borrador.ciudad} onChange={cambiar("ciudad")}>
              <option value="">Todas</option>
              {(datos?.ciudades ?? ["Cali", "Pereira", "Manizales"]).map((c) => <option key={c} value={c}>{c}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Quién ofrece">
          {(p) => (
            <Seleccion {...p} value={borrador.nivel} onChange={cambiar("nivel")}>
              <option value="">Todos</option>
              {datos && Object.entries(datos.niveles).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Buscar">
          {(p) => <Entrada {...p} type="search" value={borrador.texto} onChange={cambiar("texto")} />}
        </Campo>
        <div className="flex flex-wrap gap-3 md:col-span-4">
          <Boton type="submit">Aplicar filtros</Boton>
          {hayFiltros && (
            <Boton variante="secundario" onClick={() => { setBorrador(VACIO); setFiltros(VACIO); }}>
              Limpiar filtros
            </Boton>
          )}
        </div>
      </form>

      <section className="mt-12" aria-busy={estado === "cargando"} aria-labelledby="of-resultados">
        <h2 id="of-resultados" className="m-0 mb-6 text-lg font-semibold">
          {datos ? `${formatearNumero(datos.total)} ${datos.total === 1 ? "oferta abierta" : "ofertas abiertas"}` : "Ofertas"}
        </h2>
        {estado === "cargando" && !datos && <Cargando mensaje="Cargando ofertas." />}
        {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} conservado={Boolean(datos)} />}
        {datos && datos.total === 0 && (
          <Vacio accion={<Boton variante="secundario" onClick={() => { setBorrador(VACIO); setFiltros(VACIO); }}>Limpiar filtros</Boton>}>
            Ninguna oferta abierta coincide con estos filtros.
          </Vacio>
        )}
        {datos && datos.total > 0 && (
          <ul className="of-rejilla">
            {datos.datos.map((o) => (
              <li key={o.codigo}>
                <Tarjeta oferta={o} alAbrir={detalle.abrir} />
              </li>
            ))}
          </ul>
        )}
        {datos && (
          <Procedencia>
            Fuente: sitios oficiales de cada entidad y prensa, enlazados en el detalle de cada oferta · corte del
            catálogo {formatearFecha(datos.corte)} · solo ofertas abiertas
          </Procedencia>
        )}
      </section>
      <Detalle
        oferta={detalle.abierto?.oferta}
        cruce={detalle.abierto?.cruce}
        origen={detalle.abierto?.origen}
        abierta={Boolean(detalle.abierto)}
        alCerrar={detalle.cerrar}
      />
    </div>
  );
}
