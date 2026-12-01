export type SetupMode = "self" | "assisted";

export type HouseholdProfile = {
  preferred_name: string;
  timezone: string;
  form_of_address: string;
  setup_mode: SetupMode;
};

export type FamilyMember = {
  id: string;
  name: string;
  relationship: string;
  caption: string;
  photo_url: string | null;
};

/** A person the household approved for the companion's "call someone" action. Phone is E.164. */
export type TrustedContact = {
  id: string;
  name: string;
  relationship: string;
  phone: string;
};

export type HouseholdState = {
  role: "owner" | "caregiver" | "device";
  household_id: string;
  profile: HouseholdProfile;
  consent: boolean;
  family: FamilyMember[];
  /** Owners and caregivers always see these; paired devices only while profile sharing is on. */
  contacts: TrustedContact[];
  devices: { id: string; label: string; created_at: number }[];
  caregivers: { id: string; email: string }[];
  invitations: { id: string; expires_at: number }[];
  memory?: { enabled: boolean; revision: number };
};

export type MemoryNote = {
  id: string;
  content: string;
  created_at: number;
  updated_at: number;
  version: number;
};

export type MemoryState = { enabled: boolean; notes: MemoryNote[] };

type Account = { email: string; password: string };
type FamilyDetails = Pick<FamilyMember, "name" | "relationship" | "caption">;
type ContactDetails = Omit<TrustedContact, "id">;
export type AccessCode = { code: string; expires_at?: number; id?: string };

export const photoTypes = ["image/jpeg", "image/png", "image/webp"];
export const photoMaxBytes = 5 * 1024 * 1024;

export class HouseholdError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api/household${path}`, {
    cache: "no-store",
    credentials: "same-origin",
    ...init,
  });

  if (!response.ok) {
    const fallback = response.status === 422 ? "Check the information you entered and try again."
      : response.status === 429 ? "Too many attempts. Try again in a few minutes."
      : "Daylily couldn’t finish that request. Try again.";
    const problem = response.status < 500 ? await response.json().catch(() => null) : null;
    throw new HouseholdError(response.status, typeof problem?.detail === "string" ? problem.detail : fallback);
  }

  return response.status === 204 ? undefined as T : response.json();
}

function json<T>(path: string, method: "POST" | "PATCH" | "PUT" | "DELETE", data?: object, signal?: AbortSignal) {
  return request<T>(path, {
    method,
    headers: { "Content-Type": "application/json", "X-Companion-Request": "1" },
    body: data === undefined ? undefined : JSON.stringify(data),
    signal,
  });
}

export { request as householdRequest, json as householdJson };

export async function getHousehold(signal?: AbortSignal): Promise<HouseholdState | null> {
  try {
    return await request<HouseholdState>("/state", { signal });
  } catch (error) {
    if (error instanceof HouseholdError && error.status === 401) return null;
    throw error;
  }
}

const memberPath = (id: string) => `/family/${encodeURIComponent(id)}`;

export const householdApi = {
  register: (data: Account & HouseholdProfile & { consent: boolean }) => json<HouseholdState>("/register", "POST", data),
  login: (data: Account) => json<HouseholdState>("/login", "POST", data),
  logout: () => json<void>("/logout", "POST"),
  saveProfile: (data: Omit<HouseholdProfile, "setup_mode">) => json<HouseholdState>("/profile", "PATCH", data),
  saveConsent: (consent: boolean) => json<HouseholdState>("/consent", "PUT", { consent }),
  addFamily: (data: FamilyDetails) => json<FamilyMember>("/family", "POST", data),
  saveFamily: (id: string, data: FamilyDetails) => json<FamilyMember>(memberPath(id), "PATCH", data),
  removeFamily: (id: string) => json<void>(memberPath(id), "DELETE"),
  savePhoto: (id: string, file: File) => request<FamilyMember>(`${memberPath(id)}/photo`, {
    method: "PUT",
    headers: { "Content-Type": file.type, "X-Companion-Request": "1" },
    body: file,
  }),
  removePhoto: (id: string) => json<void>(`${memberPath(id)}/photo`, "DELETE"),
  addContact: (data: ContactDetails) => json<TrustedContact>("/contacts", "POST", data),
  saveContact: (id: string, data: Partial<ContactDetails>) => json<TrustedContact>(`/contacts/${encodeURIComponent(id)}`, "PATCH", data),
  removeContact: (id: string) => json<void>(`/contacts/${encodeURIComponent(id)}`, "DELETE"),
  pairDevice: (label: string) => json<AccessCode>("/devices/pairing", "POST", { label }),
  redeemDevice: (code: string) => json<HouseholdState>("/devices/redeem", "POST", { code }),
  revokeDevice: (id: string) => json<void>(`/devices/${encodeURIComponent(id)}`, "DELETE"),
  invite: () => json<AccessCode>("/invitations", "POST", {}),
  redeemInvite: (data: Account & { code: string }) => json<HouseholdState>("/invitations/redeem", "POST", data),
  revokeInvite: (id: string) => json<void>(`/invitations/${encodeURIComponent(id)}`, "DELETE"),
  revokeCaregiver: (id: string) => json<void>(`/caregivers/${encodeURIComponent(id)}`, "DELETE"),
  createRecoveryCode: () => json<AccessCode>("/recovery/code", "POST", {}),
  resetPassword: (data: Account & { code: string }) => json<HouseholdState>("/recovery/reset", "POST", data),
  getMemories: (signal?: AbortSignal) => request<MemoryState>("/memory", { signal }),
  setMemory: (enabled: boolean) => json<void>("/memory", "PUT", { enabled }),
  correctMemory: (id: string, content: string, version: number) => json<void>(`/memory/${encodeURIComponent(id)}`, "PATCH", { content, version }),
  removeMemory: (id: string) => json<void>(`/memory/${encodeURIComponent(id)}`, "DELETE"),
};

export function householdErrorMessage(error: unknown) {
  return error instanceof HouseholdError ? error.message : "Daylily couldn’t connect. Try again in a moment.";
}

export function householdDate(epochSeconds: number) {
  return new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" }).format(epochSeconds * 1000);
}

/** Display a stored E.164 number; US numbers as (202) 555-0143. */
export function formatPhone(e164: string) {
  const us = /^\+1(\d{3})(\d{3})(\d{4})$/.exec(e164);
  // Country codes vary in length, so other numbers stay in their stored international form.
  return us ? `(${us[1]}) ${us[2]}-${us[3]}` : e164;
}
