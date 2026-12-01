import { renderShareCard } from "@/components/brand/share-card";

export const alt =
  "Daylily: Someone to talk to, every single day. A patient conversation companion for people living with memory loss.";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function Image() {
  return renderShareCard();
}
