import type { Metadata } from "next";
import { HouseholdDashboard } from "@/components/household-dashboard";
import "../household-area.css";

export const metadata: Metadata = { title: "Your household · Daylily", referrer: "same-origin" };

export default function HouseholdPage() {
  return <HouseholdDashboard />;
}
