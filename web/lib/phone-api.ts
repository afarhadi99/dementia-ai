import { householdJson, householdRequest } from "@/lib/household-api";

export type PhoneSettings = {
  configured: boolean;
  companion_number: string | null;
  outbound_available: boolean;
  can_manage: boolean;
  number_last4: string | null;
  verified: boolean;
  requested_calls: boolean;
  outbound: boolean;
  quiet_start: string;
  quiet_end: string;
  timezone: string;
  recent_calls: { status: string; created_at: number }[];
};

export type PhoneSettingsInput = {
  number: string;
  pin: string;
  requested_calls: boolean;
  quiet_start: string;
  quiet_end: string;
};

export const phoneNumberPattern = "[+][1-9][0-9]{1,14}";
export const phoneNumberFormat = new RegExp(`^${phoneNumberPattern}$`);

export function getPhoneSettings(signal?: AbortSignal): Promise<PhoneSettings> {
  return householdRequest("/phone", { signal });
}

export function savePhoneSettings(settings: PhoneSettingsInput): Promise<void> {
  return householdJson("/phone", "PUT", settings);
}

export function unlinkPhone(): Promise<void> {
  return householdJson("/phone", "DELETE");
}

export function pausePhoneCalls(): Promise<void> {
  return householdJson("/phone/pause", "POST");
}
