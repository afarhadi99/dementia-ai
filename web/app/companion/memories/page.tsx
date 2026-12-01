import type { Metadata } from "next";
import { MemoryScreen } from "@/components/household-memory";
import "../../household-area.css";

export const metadata: Metadata = { title: "My memories · Daylily", referrer: "same-origin" };

export default function MemoriesPage() {
  return <MemoryScreen />;
}
