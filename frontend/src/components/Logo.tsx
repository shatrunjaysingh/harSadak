import { PRODUCT_NAME } from "@/lib/api";

/** A road seen from above: two edges and the centre line. Drawn, not an image, so it
 *  stays sharp at every size and changes with the product name. */
export function Mark({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect width="32" height="32" rx="8" fill="#10182b" />
      <path d="M11 27 L14 5 M21 27 L18 5" stroke="#e7eaf3" strokeWidth="2" strokeLinecap="round" />
      <path d="M16 25 V22 M16 18.5 V15.5 M16 12 V9.5" stroke="#F2B705" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

/** "Har" + "Sadak", the second half in the accent. Falls back to plain text for any
 *  other product name. */
export function Wordmark({ size = 32 }: { size?: number }) {
  const name = PRODUCT_NAME;
  const split = name === "HarSadak" ? ["Har", "Sadak"] : [name, ""];
  return (
    <span className="inline-flex items-center gap-2.5">
      <Mark size={size} />
      <span style={{ fontFamily: "var(--font-display)", fontWeight: 700, fontSize: size * 0.62, letterSpacing: "-0.02em" }}>
        {split[0]}
        <span style={{ color: "var(--accent)" }}>{split[1]}</span>
      </span>
    </span>
  );
}
