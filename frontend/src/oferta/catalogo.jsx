// Catálogo de oferta (ADR 0016): ofertas reales de apoyo a comerciantes afectados por el sismo, con
// entidad, lugar, tipo de apoyo, requisitos y fuente. Los filtros se aplican al elegirlos (sin botón),
// con el total de resultados y Limpiar filtros. La búsqueda por texto espera a que se deje de escribir.
import { useEffect, useMemo, useState } from "react";
import { usarConsulta } from "../comun/usar-consulta.js";
import { Boton } from "../comun/ui/boton.jsx";
import { Campo, Entrada, Seleccion } from "../comun/ui/campo.jsx";
import { Cargando, ErrorDeCarga, Procedencia, Vacio } from "../comun/ui/estado.jsx";
import { formatearFecha, formatearNumero } from "../comun/formato.js";
import { Detalle, Tarjeta, usarDetalle } from "./comun.jsx";
import { ESPERA_TEXTO_MS, VACIO, hayFiltros, rutaDeOfertas } from "./filtros.js";

export default function Catalogo() {
  const [filtros, setFiltros] = useState(VACIO);
  const [texto, setTexto] = useState("");
  const { estado, datos, error, recargar } = usarConsulta(useMemo(() => rutaDeOfertas(filtros), [filtros]), { publico: true });
  const detalle = usarDetalle();
  const conFiltros = hayFiltros(filtros) || Boolean(texto);
  const cambiar = (campo) => (e) => setFiltros((f) => ({ ...f, [campo]: e.target.value }));
  const limpiar = () => {
    setTexto("");
    setFiltros(VACIO);
  };

  useEffect(() => {
    const limpio = texto.trim();
    const espera = setTimeout(() => setFiltros((f) => (f.texto === limpio ? f : { ...f, texto: limpio })), ESPERA_TEXTO_MS);
    return () => clearTimeout(espera);
  }, [texto]);

  return (
    <div>
      <p className="m-0 mb-2 text-xs font-semibold uppercase tracking-widest text-secundario">Oferta institucional</p>
      <h1>Apoyos abiertos para negocios afectados</h1>
      <p className="mt-0 max-w-[48rem] text-secundario">
        Créditos, apoyos en dinero, lugares para vender y alivios que ofrecen el Gobierno, las gobernaciones, las
        alcaldías y otras organizaciones. Cada oferta lleva su fuente y la fecha en que se consultó.
      </p>

      <div className="of-filtros mt-8" role="search" aria-label="Filtrar ofertas">
        <Campo etiqueta="Tipo de apoyo">
          {(p) => (
            <Seleccion {...p} value={filtros.foco} onChange={cambiar("foco")}>
              <option value="">Todos</option>
              {datos && Object.entries(datos.focos).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Ciudad">
          {(p) => (
            <Seleccion {...p} value={filtros.ciudad} onChange={cambiar("ciudad")}>
              <option value="">Todas</option>
              {(datos?.ciudades ?? ["Cali", "Pereira", "Manizales"]).map((c) => <option key={c} value={c}>{c}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Quién ofrece">
          {(p) => (
            <Seleccion {...p} value={filtros.nivel} onChange={cambiar("nivel")}>
              <option value="">Todos</option>
              {datos && Object.entries(datos.niveles).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Entidad">
          {(p) => (
            <Seleccion {...p} value={filtros.entidad} onChange={cambiar("entidad")}>
              <option value="">Todas</option>
              {datos?.entidades && Object.entries(datos.entidades).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Seleccion>
          )}
        </Campo>
        <Campo etiqueta="Buscar">
          {(p) => <Entrada {...p} type="search" value={texto} onChange={(e) => setTexto(e.target.value)} />}
        </Campo>
        {conFiltros && (
          <div className="of-filtros-acciones">
            <Boton variante="secundario" onClick={limpiar}>
              Limpiar filtros
            </Boton>
          </div>
        )}
      </div>

      <section className="mt-12" aria-busy={estado === "cargando"} aria-labelledby="of-resultados">
        <h2 id="of-resultados" className="m-0 mb-6 text-lg font-semibold">
          {datos ? `${formatearNumero(datos.total)} ${datos.total === 1 ? "oferta abierta" : "ofertas abiertas"}` : "Ofertas"}
        </h2>
        {estado === "cargando" && !datos && <Cargando mensaje="Cargando ofertas." />}
        {estado === "error" && <ErrorDeCarga error={error} alReintentar={recargar} conservado={Boolean(datos)} />}
        {datos && datos.total === 0 && (
          <Vacio accion={<Boton variante="secundario" onClick={limpiar}>Limpiar filtros</Boton>}>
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
