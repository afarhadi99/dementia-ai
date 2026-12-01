/** Site-wide constants used by metadata, the manifest, robots, sitemap and share images. */

const fallbackUrl = "https://dementia-ai.onrender.com";

function resolveSiteUrl(): string {
  const raw = process.env.NEXT_PUBLIC_SITE_URL || process.env.RENDER_EXTERNAL_URL || fallbackUrl;
  try {
    return new URL(raw).origin;
  } catch {
    return fallbackUrl;
  }
}

export const site = {
  name: "Daylily",
  title: "Daylily — a patient conversation companion for memory loss",
  tagline: "Someone to talk to, every single day.",
  description:
    "A patient voice companion for people living with memory loss, shaped by the family who knows them best. Calm daily conversation, with caregivers in control.",
  keywords: [
    "dementia companion",
    "memory loss",
    "Alzheimer's",
    "voice companion",
    "conversation companion",
    "family caregivers",
    "caregiving",
    "older adults",
  ],
  url: resolveSiteUrl(),
  locale: "en_US",
  colors: {
    paper: "#f5efe3",
    paperDeep: "#ebe2d0",
    card: "#fbf7ee",
    ink: "#17231c",
    muted: "#525c55",
    garden: "#24412f",
    bloom: "#d9622b",
    bloomInk: "#a5431a",
    bloomSoft: "#f6dfcb",
    sun: "#f2b33d",
    border: "#dcd2bf",
  },
} as const;
