// Don Dato dibujado en código (ADR 0015): un señor de plaza de mercado con sombrero de paja,
// bigote gris y delantal azul cielo. Sin imagen generada, sin emoji, sin marca.
// Tres estados en data-estado, animados en don-dato.css; con movimiento reducido queda quieto,
// pero el estado se sigue viendo. Es decorativo: el estado se anuncia por texto, no por el dibujo.
const TRAZO = "#171919";
const PIEL = "#D9A074";
const PIEL_SOMBRA = "#B87D52";
const CANA = "#8A93A0";
const PAJA = "#D8B56E";
const PAJA_ALA = "#C9A25B";
const CIELO = "var(--tr-cielo-medio, #3d9bd1)";
const CIELO_TINTA = "var(--tr-cielo-tinta, #0b6a9a)";
const CIELO_FONDO = "var(--tr-cielo-fondo, #eaf6fd)";

export function Avatar({ estado = "reposo", tamano = 56 }) {
  return (
    <svg className="dd-avatar" data-estado={estado} width={tamano} height={tamano} viewBox="0 0 64 64" aria-hidden="true" focusable="false">
      <circle cx="32" cy="32" r="32" fill={CIELO_FONDO} />
      <g className="dd-ondas" fill="none" stroke={CIELO_TINTA} strokeWidth="2" strokeLinecap="round">
        <path d="M10.5 26 Q7.5 32 10.5 38" />
        <path d="M5.5 22.5 Q0.5 32 5.5 41.5" />
        <path d="M53.5 26 Q56.5 32 53.5 38" />
        <path d="M58.5 22.5 Q63.5 32 58.5 41.5" />
      </g>
      <path d="M7 64 C9 52 19 47 32 47 C45 47 55 52 57 64 Z" fill="#FFFFFF" stroke={TRAZO} strokeWidth="1.4" strokeLinejoin="round" />
      <path d="M23.5 64 L25.2 50.5 C28.5 52.4 35.5 52.4 38.8 50.5 L40.5 64 Z" fill={CIELO} stroke={TRAZO} strokeWidth="1.2" strokeLinejoin="round" />
      <path d="M25.2 50.5 L26.6 44.5 M38.8 50.5 L37.4 44.5" stroke={CIELO_TINTA} strokeWidth="2.4" strokeLinecap="round" />
      <rect x="28" y="39.5" width="8" height="9" rx="3" fill={PIEL_SOMBRA} />
      <g className="dd-cabeza">
        <circle cx="18.2" cy="31" r="3" fill={PIEL} stroke={TRAZO} strokeWidth="1.2" />
        <circle cx="45.8" cy="31" r="3" fill={PIEL} stroke={TRAZO} strokeWidth="1.2" />
        <path d="M19.2 25.5 C17.4 28.5 17.6 32 19.2 34.5 M44.8 25.5 C46.6 28.5 46.4 32 44.8 34.5" stroke={CANA} strokeWidth="2.6" strokeLinecap="round" fill="none" />
        <ellipse cx="32" cy="30" rx="13.4" ry="15.4" fill={PIEL} stroke={TRAZO} strokeWidth="1.4" />
        <ellipse cx="32" cy="21.8" rx="23" ry="5.2" fill={PAJA_ALA} stroke={TRAZO} strokeWidth="1.4" />
        <path d="M19.6 21.4 C19.6 8.6 44.4 8.6 44.4 21.4 C40 23.4 24 23.4 19.6 21.4 Z" fill={PAJA} stroke={TRAZO} strokeWidth="1.4" strokeLinejoin="round" />
        <path d="M19.8 19.2 C26 21.6 38 21.6 44.2 19.2" stroke={TRAZO} strokeWidth="3" fill="none" />
        <path d="M20 20.7 C26 23.1 38 23.1 44 20.7" stroke={CIELO} strokeWidth="1.2" fill="none" />
        <g className="dd-cejas" stroke={CANA} strokeWidth="1.9" strokeLinecap="round" fill="none">
          <path d="M22.4 26.6 Q26.2 24.4 29.8 26.2" />
          <path d="M34.2 26.2 Q37.8 24.4 41.6 26.6" />
        </g>
        <ellipse className="dd-ojo" cx="26.3" cy="30.2" rx="1.7" ry="2.1" fill={TRAZO} />
        <ellipse className="dd-ojo" cx="37.7" cy="30.2" rx="1.7" ry="2.1" fill={TRAZO} />
        <path d="M23.4 33.4 Q26.3 35.2 29.2 33.4 M34.8 33.4 Q37.7 35.2 40.6 33.4" stroke={PIEL_SOMBRA} strokeWidth="1" strokeLinecap="round" fill="none" />
        <path d="M32 31.4 Q30.4 35.6 32.8 36.6" stroke={PIEL_SOMBRA} strokeWidth="1.3" strokeLinecap="round" fill="none" />
        <path className="dd-boca" d="M27.4 42.8 Q32 46.4 36.6 42.8" stroke={TRAZO} strokeWidth="1.7" strokeLinecap="round" fill="none" />
        <ellipse className="dd-boca-abierta" cx="32" cy="43.6" rx="3.3" ry="2.5" fill={TRAZO} />
        <path d="M22.6 38.8 C25.8 35.2 29.8 36.2 32 37.8 C34.2 36.2 38.2 35.2 41.4 38.8 C38.2 40.8 34.6 40 32 39.4 C29.4 40 25.8 40.8 22.6 38.8 Z" fill={CANA} stroke={TRAZO} strokeWidth="0.9" strokeLinejoin="round" />
      </g>
    </svg>
  );
}
