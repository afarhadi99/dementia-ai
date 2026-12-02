import { fetch } from "expo/fetch";
import { File } from "expo-file-system";

const configuredOrigin = process.env.EXPO_PUBLIC_DAYLILY_URL || "https://dementia-ai.onrender.com";
const origin = new URL(configuredOrigin);
if (origin.protocol !== "https:" || origin.pathname !== "/" || origin.search || origin.hash || origin.username || origin.password) {
  throw new Error("EXPO_PUBLIC_DAYLILY_URL must be an HTTPS origin.");
}
export const webOrigin = origin.origin;

export type Person = { id: string; name: string; relationship: string; caption: string; photo_url: string | null };
export type Contact = { id: string; name: string; relationship: string; phone: string };
export type Household = {
  household_id: string;
  consent: boolean;
  profile: { preferred_name: string; form_of_address: string };
  family: Person[];
  contacts: Contact[];
  memory?: { enabled: boolean; revision: number };
};
export type Note = { id: string; content: string; version: number };
export type Memory = { enabled: boolean; notes: Note[] };
export type Conversation = { session_id: string; audio_input: boolean };
export type Reply = { reply: string; audio_base64: string | null; audio_type: string | null; action?: "contacts" | null };
export type Reminder = {
  id: string; name: string; wording: string; due_at: number; timezone: string;
  status: string; actionable: boolean;
};

export class ApiError extends Error {
  constructor(readonly status: number, message: string) { super(message); }
}

export function messageFor(error: unknown) {
  return error instanceof ApiError ? error.message : "Couldn’t reach Daylily. Please check your connection and try again.";
}

async function request(path: string, token?: string, init?: RequestInit) {
  const headers = new Headers(init?.headers);
  headers.set("X-Companion-Request", "1");
  if (token) headers.set("Authorization", "Bearer " + token);
  const controller = new AbortController();
  const cancel = () => controller.abort();
  if (init?.signal?.aborted) cancel();
  init?.signal?.addEventListener("abort", cancel, { once: true });
  const timer = setTimeout(cancel, path.endsWith("/turn") ? 82_000 : 15_000);
  try {
    const response = await fetch(webOrigin + path, {
      ...init, headers, signal: controller.signal, credentials: "omit", redirect: "error",
    });
    if (!response.ok) {
      const problem = await response.json().catch(() => null);
      throw new ApiError(response.status, typeof problem?.detail === "string"
        ? problem.detail : "Daylily couldn’t finish that request. Please try again.");
    }
    return response;
  } finally {
    clearTimeout(timer);
    init?.signal?.removeEventListener("abort", cancel);
  }
}

async function json<T>(path: string, token?: string, method = "GET", body?: object, signal?: AbortSignal): Promise<T> {
  const response = await request(path, token, {
    method, signal, headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  return response.status === 204 ? undefined as T : response.json();
}

const householdPath = "/api/household";
const companionPath = "/api/companion";
const memoryPath = householdPath + "/memory";
const remindersPath = householdPath + "/medications";
const reminderActionPath = (id: string) => remindersPath + "/occurrences/" + encodeURIComponent(id);

export const api = {
  pair: (code: string) => json<{ access_token: string; household: Household }>(householdPath + "/devices/redeem-mobile", undefined, "POST", { code }),
  state: (token: string, signal?: AbortSignal) => json<Household>(householdPath + "/state", token, "GET", undefined, signal),
  unpair: (token: string) => json<void>(householdPath + "/logout", token, "POST"),
  memories: (token: string, signal?: AbortSignal) => json<Memory>(memoryPath, token, "GET", undefined, signal),
  setMemory: (token: string, enabled: boolean) => json<void>(memoryPath, token, "PUT", { enabled }),
  correctMemory: (token: string, note: Note, content: string) => json<void>(memoryPath + "/" + encodeURIComponent(note.id), token, "PATCH", { content, version: note.version }),
  forgetMemory: (token: string, id: string) => json<void>(memoryPath + "/" + encodeURIComponent(id), token, "DELETE"),
  today: (token: string, signal?: AbortSignal) => json<{ items: Reminder[]; server_now: number }>(remindersPath + "/today", token, "GET", undefined, signal),
  reminderAction: (token: string, id: string, action: "deliver" | "acknowledge" | "decline", signal?: AbortSignal) =>
    json<void>(reminderActionPath(id) + "/action", token, "POST", { action }, signal),
  reminderAudio: (token: string, id: string, signal: AbortSignal) => request(reminderActionPath(id) + "/audio", token, { method: "POST", signal }),
  phone: (token: string, signal?: AbortSignal) => json<{ configured: boolean; companion_number: string | null }>(householdPath + "/phone", token, "GET", undefined, signal),
  startConversation: (token: string, signal?: AbortSignal) => json<Conversation>(companionPath + "/session", token, "POST", {}, signal),
  closeConversation: (token: string, id: string) => json<void>(companionPath + "/session/" + encodeURIComponent(id), token, "DELETE"),
  async turn(token: string, id: string, input: string | File, signal: AbortSignal): Promise<Reply> {
    const body = new FormData();
    body.set("session_id", id);
    if (typeof input === "string") body.set("text", input);
    else body.set("audio", input, "voice.m4a");
    return (await request(companionPath + "/turn", token, { method: "POST", body, signal })).json();
  },
};

export function familyImage(path: string, token: string) {
  if (!/^\/api\/household\/family\/[a-f0-9]+\/photo(?:\?v=[a-zA-Z0-9_-]+)?$/.test(path)) return undefined;
  return { uri: webOrigin + path, headers: { Authorization: "Bearer " + token } };
}

export function reminderTime(item: Reminder) {
  return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZone: item.timezone, timeZoneName: "short" }).format(item.due_at * 1000);
}
