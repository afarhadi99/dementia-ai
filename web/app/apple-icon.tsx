import { ImageResponse } from "next/og";
import { IconTile } from "@/components/brand/icon-tile";

/*
  Paper tiles with the mark. 180 is the apple-touch-icon; 192 and 512 are also used by the web app
  manifest (app/manifest.ts), so their URLs are /apple-icon/192 and /apple-icon/512.
*/
const iconSizes = [180, 192, 512] as const;

export function generateImageMetadata() {
  return iconSizes.map((px) => ({
    id: String(px),
    size: { width: px, height: px },
    contentType: "image/png",
  }));
}

export default async function AppleIcon({ id }: { id: Promise<string | number> }) {
  const requested = Number(await id);
  const px = iconSizes.find((s) => s === requested) ?? 180;
  return new ImageResponse(<IconTile size={px} />, { width: px, height: px });
}
