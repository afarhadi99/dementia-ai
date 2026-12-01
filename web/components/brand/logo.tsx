import { cn } from "@/lib/utils";

/**
 * Geometry of the Daylily mark: a daylily seen from the front. Three broad petals over three
 * narrower sepals, a golden throat and a garden-green centre, drawn on a 64-unit grid. The centre
 * sits on (32, 32) so the throat and centre land on whole pixels at 16px and 32px, which keeps the
 * favicon crisp. Keep app/icon.svg in sync with these values.
 */
export const LOGO_MARK = {
  colors: { petal: "#d9622b", sepal: "#b8471b", throat: "#f2b33d", centre: "#24412f" },
  sepal: "M0 -4 C -8 -11, -7.5 -21, 0 -29 C 7.5 -21, 8 -11, 0 -4 Z",
  petal: "M0 -2 C -13 -9, -13.5 -22, 0 -30 C 13.5 -22, 13 -9, 0 -2 Z",
  sepalAngles: [60, 180, 300],
  petalAngles: [0, 120, 240],
  throatRadius: 9,
  centreRadius: 4,
} as const;

/** The mark as a standalone SVG document string (for generated images and data URIs). */
export function logoMarkSvg(): string {
  const { colors, sepal, petal, sepalAngles, petalAngles, throatRadius, centreRadius } = LOGO_MARK;
  const sepals = sepalAngles.map((a) => `<path transform="rotate(${a})" fill="${colors.sepal}" d="${sepal}"/>`).join("");
  const petals = petalAngles.map((a) => `<path transform="rotate(${a})" fill="${colors.petal}" d="${petal}"/>`).join("");
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><g transform="translate(32 32)">` +
    `${sepals}${petals}<circle r="${throatRadius}" fill="${colors.throat}"/>` +
    `<circle r="${centreRadius}" fill="${colors.centre}"/></g></svg>`
  );
}

/** The mark as a data URI, ready for an <img src>. */
export function logoMarkDataUri(): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(logoMarkSvg())}`;
}

export function LogoMark({ className, title }: { className?: string; title?: string }) {
  const { colors, sepal, petal, sepalAngles, petalAngles, throatRadius, centreRadius } = LOGO_MARK;
  return (
    <svg viewBox="0 0 64 64" className={cn("size-8 shrink-0", className)} role={title ? "img" : undefined}
      aria-hidden={title ? undefined : true} aria-label={title}>
      <g transform="translate(32 32)">
        {sepalAngles.map((angle) => (
          <path key={angle} transform={`rotate(${angle})`} fill={colors.sepal} d={sepal} />
        ))}
        {petalAngles.map((angle) => (
          <path key={angle} transform={`rotate(${angle})`} fill={colors.petal} d={petal} />
        ))}
        <circle r={throatRadius} fill={colors.throat} />
        <circle r={centreRadius} fill={colors.centre} />
      </g>
    </svg>
  );
}

/** Mark plus the "Daylily" wordmark. */
export function Logo({ className, markClassName }: { className?: string; markClassName?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5 text-ink", className)}>
      <LogoMark className={markClassName} />
      <span className="font-display-soft text-[1.625rem] font-semibold leading-none tracking-[-0.03em]">Daylily</span>
    </span>
  );
}
