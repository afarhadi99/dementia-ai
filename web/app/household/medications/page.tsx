import type { Metadata } from "next";
import { HouseholdMedications } from "@/components/household-medications";
import "../../household-area.css";

export const metadata: Metadata = { title: "Medication reminders", referrer: "same-origin" };

export default function MedicationsPage() {
  return <HouseholdMedications />;
}
