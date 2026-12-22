/**
 * The login panel's illustration, in the place Indicus shows its agent orbit: a road in
 * perspective, a camera on a pole, and a rider passing through its view. Drawn with the
 * theme's own colours, so it follows light and dark.
 */
export function RoadScene({ size = 250 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 250 250" aria-hidden>
      <defs>
        <linearGradient id="road" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="var(--border)" stopOpacity="0.4" />
          <stop offset="1" stopColor="var(--border-strong)" />
        </linearGradient>
      </defs>
      <circle cx="125" cy="125" r="118" fill="none" stroke="var(--border)" strokeDasharray="3 6" />
      <path d="M105 40 L145 40 L215 225 L35 225 Z" fill="url(#road)" />
      <path d="M125 50 V68 M125 86 V110 M125 130 V162 M125 184 V222" stroke="#F2B705" strokeWidth="4" strokeLinecap="round" />
      {/* camera on a pole, and its field of view */}
      <path d="M200 70 V200" stroke="var(--fg)" strokeWidth="3" strokeLinecap="round" />
      <rect x="180" y="62" width="26" height="14" rx="3" fill="var(--fg)" />
      <g className="animate-breathe"><path d="M180 69 L70 150 L150 190 Z" fill="var(--accent)" fillOpacity="0.12" /></g>
      {/* rider */}
      <g transform="translate(92 150)">
        <circle cx="0" cy="22" r="8" fill="none" stroke="var(--fg)" strokeWidth="3" />
        <circle cx="34" cy="22" r="8" fill="none" stroke="var(--fg)" strokeWidth="3" />
        <path d="M0 22 L14 6 L30 6 L34 22" fill="none" stroke="var(--fg)" strokeWidth="3" strokeLinejoin="round" />
        <circle cx="18" cy="-10" r="6" fill="var(--jade)" />
        <path d="M18 -4 L16 8" stroke="var(--fg)" strokeWidth="3" strokeLinecap="round" />
      </g>
      {/* the box the system draws */}
      <rect x="80" y="130" width="60" height="54" rx="3" fill="none" stroke="var(--jade)" strokeWidth="2" strokeDasharray="5 3" />
      <rect x="80" y="120" width="44" height="11" rx="2" fill="var(--jade)" />
      <text x="84" y="128.5" fontSize="8" fontFamily="var(--font-mono)" fill="#fff">helmet ✓</text>
    </svg>
  );
}
