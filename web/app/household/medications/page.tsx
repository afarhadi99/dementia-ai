import type { Metadata } from "next";
import { HouseholdMedications } from "@/components/household-medications";
import "../../household-area.css";
import "./medication.css";

export const metadata: Metadata = { title: "Medication reminders · Daylily", referrer: "same-origin" };

export default function MedicationsPage() {
  return <HouseholdMedications />;
}
