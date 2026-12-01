import { cn } from "@/lib/utils";

/**
 * A single daylily petal, drawn as a quiet decorative shape. Purely ornamental.
 * Colour comes from `currentColor`, so set it with a text-* class.
 */
export function Petal({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 40 100" aria-hidden="true" focusable="false" className={cn("pointer-events-none", className)}>
      <path fill="currentColor" d="M20 100 C 4 78, 0 44, 20 0 C 40 44, 36 78, 20 100 Z" />
    </svg>
  );
}

/** Three petals fanned out like the logo bloom, for corners and margins. */
export function PetalSpray({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 120 120" aria-hidden="true" focusable="false" className={cn("pointer-events-none", className)}>
      <g transform="translate(60 66)">
        {[-38, 0, 38].map((angle) => (
          <path key={angle} transform={`rotate(${angle})`} fill="currentColor"
            d="M0 0 C -13 -16, -14 -40, 0 -58 C 14 -40, 13 -16, 0 0 Z" />
        ))}
      </g>
    </svg>
  );
}
