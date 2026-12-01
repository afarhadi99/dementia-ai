export type Session = {
  session_id: string;
  mode: "demo" | "modal" | "household";
  audio_input?: boolean;
};

export type Turn = {
  transcript: string | null;
  reply: string;
  audio_base64: string | null;
  audio_type: string | null;
  /** "contacts" when the person asked for help or to call someone; the companion then offers trusted contacts. */
  action?: "contacts" | null;
};

export class GatewayError extends Error {
  constructor(readonly status: number) {
    super(`Gateway request failed (${status})`);
  }
}

const privateHeaders = { "X-Companion-Request": "1" };

function base(privateSession: boolean) {
  return privateSession ? "/api/companion" : "/api";
}

export async function startSession(privateSession = false): Promise<Session> {
  const response = await fetch(`${base(privateSession)}/session`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(privateSession ? privateHeaders : {}) },
    body: "{}",
    signal: AbortSignal.timeout(20_000),
  });
  if (!response.ok) throw new GatewayError(response.status);
  return response.json();
}

export async function sendTurn(
  session: Session,
  message: { text: string } | { audio: Blob },
  signal: AbortSignal,
): Promise<Turn> {
  const form = new FormData();
  form.set("session_id", session.session_id);
  if ("text" in message) {
    form.set("text", message.text);
  } else {
    const container = message.audio.type.split(/[;/]/)[1] || "webm";
    form.set("audio", message.audio, `voice.${container}`);
  }

  const privateSession = session.mode === "household";
  const response = await fetch(`${base(privateSession)}/turn`, {
    method: "POST", body: form, signal, headers: privateSession ? privateHeaders : undefined,
  });
  if (!response.ok) throw new GatewayError(response.status);
  return response.json();
}

export function closeSession(session: Session) {
  const privateSession = session.mode === "household";
  return fetch(`${base(privateSession)}/session/${encodeURIComponent(session.session_id)}`, {
    method: "DELETE",
    headers: privateSession ? privateHeaders : undefined,
    keepalive: true,
  }).catch(() => undefined);
}
