import type { Metadata } from "next";
import { SetupScreen, type SetupView } from "@/components/household-setup";
import "../household-area.css";

export const metadata: Metadata = { title: "Set up Daylily", referrer: "same-origin" };

export default async function SetupPage({ searchParams }: { searchParams: Promise<{ view?: string | string[] }> }) {
  const { view } = await searchParams;
  const chosen: SetupView = view === "login" || view === "pair" || view === "invite" || view === "recovery" ? view : "register";
  return <SetupScreen key={chosen} view={chosen} />;
}
