// Pie de toda pantalla: contacto por WhatsApp y Telegram con su QR, el equipo y los patrocinadores
// de la GovTech Hackathon 2026 (logos tomados de hack.usecroma.com, sección de aliados).
const PATROCINADORES = [
  { nombre: "Croma", archivo: "croma.svg" },
  { nombre: "Claude Community", archivo: "claude-community.webp" },
  { nombre: "MotherDuck", archivo: "motherduck.svg" },
  { nombre: "TypeSafe AI", archivo: "typesafe.png" },
  { nombre: "ClickHouse", archivo: "clickhouse.png" },
  { nombre: "Firecrawl", archivo: "firecrawl.svg" },
];

function Contacto({ qr, logo, canal, dato, enlace, texto }) {
  return (
    <a href={enlace} target="_blank" rel="noopener noreferrer" className="flex items-center gap-3 no-underline">
      <img src={`/pie/${qr}`} alt={`Código QR de ${canal}`} width="88" height="88" className="h-22 w-22 shrink-0 bg-white" />
      <img src={`/pie/${logo}`} alt="" width="28" height="28" className="h-7 w-7 shrink-0" />
      <span className="text-sm leading-snug">
        <span className="block text-tinta/70">{texto}</span>
        <span className="block font-semibold">{canal}: {dato}</span>
      </span>
    </a>
  );
}

export function Pie() {
  return (
    <footer className="border-t border-tinta/15 bg-fondo px-4 py-8 md:px-10" aria-label="Contacto y créditos">
      <div className="flex flex-col gap-6 md:flex-row md:flex-wrap md:items-center md:gap-10">
        <Contacto
          qr="qr-whatsapp.svg" logo="whatsapp.svg" canal="WhatsApp" dato="+1 201 586 6149"
          enlace="https://wa.me/12015866149?text=Hola%2C%20soy%20damnificado%20del%20sismo%20del%2010%20de%20agosto%20y%20quiero%20ver%20la%20oferta%20que%20puedo%20recibir"
          texto="¿Eres damnificado del sismo del 10 de agosto? Mira la oferta que puedes recibir"
        />
        <Contacto
          qr="qr-telegram.svg" logo="telegram.svg" canal="Telegram" dato="@reactivacion_sismo_bot"
          enlace="https://t.me/reactivacion_sismo_bot" texto="También por Telegram"
        />
      </div>
      <div className="mt-8 flex flex-wrap items-center gap-x-8 gap-y-4 border-t border-tinta/10 pt-6">
        <img src="/pie/logo-govtech-negro.png" alt="GovTech Hackathon 2026" className="h-6 w-auto" />
        {PATROCINADORES.map((p) => (
          <img key={p.nombre} src={`/pie/${p.archivo}`} alt={p.nombre} title={p.nombre} className="h-6 w-auto max-w-32 object-contain" />
        ))}
      </div>
      <p className="mt-6 text-sm text-tinta/70">
        © 2026 BlackBox Labs · GovTech Hackathon 2026 · TRAZA, las ayudas llegan a donde deben.
      </p>
    </footer>
  );
}
