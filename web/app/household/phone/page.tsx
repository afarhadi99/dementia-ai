import type { Metadata } from "next";
import { HouseholdPhone } from "@/components/household-phone";
import "../../household-area.css";
import "./phone.css";

export const metadata: Metadata = { title: "Phone settings · Daylily", referrer: "same-origin" };

export default async function PhonePage({ searchParams }: { searchParams: Promise<{ source?: string | string[] }> }) {
  const { source } = await searchParams;
  return <HouseholdPhone fromCompanion={source === "companion"} />;
}
