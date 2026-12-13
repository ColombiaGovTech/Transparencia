// Entrada del negocio afectado (flujo I2): antes de registrarse, la persona dice si ya tiene
// cuenta, si es su primera vez o si se registró por chat y quiere seguir su apoyo con el número
// de solicitud. Es pública y no llama a la API.
import { Boton } from "../comun/ui/boton.jsx";
import { Foto } from "../comun/ui/foto.jsx";
import { FOTOS } from "../comun/fotos.js";

export const CAMINOS = [
  {
    id: "entrar",
    titulo: "Ya tengo cuenta",
    texto: "Entre con su correo y su clave para ver su código QR y las entregas que recibió.",
    accion: "Entrar",
    destino: "#/entrada",
    variante: "principal",
  },
  {
    id: "registrarme",
    titulo: "Es mi primera vez",
    texto:
      "Cuéntenos de su negocio por escrito o con una nota de voz. Al terminar le damos su número de solicitud y su código QR.",
    accion: "Registrarme",
    destino: "#/registro/chat",
    variante: "secundario",
  },
  {
    id: "seguir",
    titulo: "Me registré y no tengo cuenta",
    texto: "Consulte cómo va su apoyo con el número de solicitud que recibió al registrarse y su teléfono.",
    accion: "Seguir mi apoyo",
    destino: "#/registro/seguir",
    variante: "secundario",
  },
];

export default function Inicio() {
  return (
    <section aria-labelledby="titulo-pagina" className="max-w-3xl">
      <Foto
        foto={FOTOS.manizalesMercado}
        prioridad
        proporcion="aspect-[16/7] md:aspect-[21/7]"
        tamanos="(min-width: 48rem) 48rem, 100vw"
        className="mb-6"
      />
      <h1 id="titulo-pagina">Soy un negocio afectado</h1>
      <p className="mt-0 max-w-[48rem] text-secundario">
        Si el sismo dañó su negocio, aquí pide apoyo o consulta el que ya pidió.
      </p>
      <ul className="m-0 mt-6 list-none border-t border-regla p-0">
        {CAMINOS.map((c) => (
          <li key={c.id} className="grid gap-3 border-b border-regla py-5 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center sm:gap-6">
            <div>
              <h2 className="m-0 text-lg">{c.titulo}</h2>
              <p className="m-0 mt-1 text-secundario">{c.texto}</p>
            </div>
            <Boton asChild variante={c.variante} className="justify-self-start">
              <a href={c.destino}>{c.accion}</a>
            </Boton>
          </li>
        ))}
      </ul>
    </section>
  );
}
