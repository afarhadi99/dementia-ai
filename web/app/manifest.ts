import type { MetadataRoute } from "next";
import { site } from "@/lib/site";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: site.title,
    short_name: site.name,
    description: site.description,
    id: "/",
    start_url: "/",
    scope: "/",
    display: "standalone",
    lang: "en",
    background_color: site.colors.paper,
    theme_color: site.colors.paper,
    categories: ["health", "lifestyle", "social"],
    icons: [
      { src: "/icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" },
      { src: "/apple-icon/192", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/apple-icon/512", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/apple-icon/192", sizes: "192x192", type: "image/png", purpose: "maskable" },
      { src: "/apple-icon/512", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
