import { householdJson, householdRequest } from "@/lib/household-api";

export type MedicationSchedule = {
  id: string;
  version: number;
  name: string;
  wording: string;
  times: string[];
  timezone: string;
  start_date: string;
  end_date: string | null;
  paused: boolean;
  quiet_start: string | null;
  quiet_end: string | null;
};

export type MedicationOccurrenceStatus = "upcoming" | "due" | "delivered" | "acknowledged" | "declined" | "unanswered" | "failed" | "quiet";

export type MedicationOccurrence = {
  id: string;
  schedule_id: string;
  name: string;
  wording: string;
  time: string;
  due_at: number;
  timezone: string;
  status: MedicationOccurrenceStatus;
  actionable: boolean;
};

export type MedicationAction = "deliver" | "acknowledge" | "decline" | "fail";
type MedicationScheduleFields = Omit<MedicationSchedule, "id" | "version">;
type CreateMedicationSchedule = MedicationScheduleFields & { paired_device_notice: true };
type EditMedicationSchedule = MedicationScheduleFields & { version: number };

export const maxMedicationTimes = 8;

const medicationsPath = "/medications";
const schedulePath = (id: string) => `${medicationsPath}/${encodeURIComponent(id)}`;

export function getMedicationToday(signal?: AbortSignal): Promise<{ items: MedicationOccurrence[]; server_now: number }> {
  return householdRequest(`${medicationsPath}/today`, { signal });
}

export function actOnMedication(id: string, action: MedicationAction, signal?: AbortSignal): Promise<void> {
  return householdJson(`${medicationsPath}/occurrences/${encodeURIComponent(id)}/action`, "POST", { action }, signal);
}

export function getMedicationSchedules(signal?: AbortSignal): Promise<{ schedules: MedicationSchedule[]; timezone: string }> {
  return householdRequest(medicationsPath, { signal });
}

export function createMedicationSchedule(data: CreateMedicationSchedule): Promise<MedicationSchedule> {
  return householdJson(medicationsPath, "POST", data);
}

export function editMedicationSchedule(id: string, data: EditMedicationSchedule): Promise<MedicationSchedule> {
  return householdJson(schedulePath(id), "PUT", data);
}

export function removeMedicationSchedule(id: string, version: number): Promise<void> {
  return householdJson(`${schedulePath(id)}?version=${encodeURIComponent(version)}`, "DELETE");
}

export function formatMedicationOccurrenceTime({ due_at, timezone }: MedicationOccurrence) {
  return new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: timezone, timeZoneName: "short" }).format(due_at * 1000);
}
