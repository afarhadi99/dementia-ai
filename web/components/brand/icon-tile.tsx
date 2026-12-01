import { logoMarkDataUri } from "@/components/brand/logo";
import { site } from "@/lib/site";

/**
 * A full-bleed paper tile with the mark centred, for `next/og` ImageResponse (apple-touch-icon and
 * manifest icons). The tile is square with no transparency so iOS and Android masks can round it,
 * and the mark stays well inside the maskable safe zone (a centred circle 80% of the tile wide).
 */
export function IconTile({ size }: { size: number }) {
  const mark = Math.round(size * 0.64);
  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: `radial-gradient(circle at 50% 42%, ${site.colors.card} 0%, ${site.colors.paper} 58%, ${site.colors.paperDeep} 100%)`,
      }}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- rendered by Satori, not the browser */}
      <img src={logoMarkDataUri()} width={mark} height={mark} alt="" />
    </div>
  );
}
