"use client";

import Link from "next/link";
import { Bell, Check, Volume2, VolumeX } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { HouseholdError } from "@/lib/household-api";
import { actOnMedication, formatMedicationOccurrenceTime, getMedicationToday, type MedicationOccurrence } from "@/lib/medication-api";
import { useReminderVoice } from "@/lib/use-reminder-voice";

const windowSeconds = 15 * 60;
type Snapshot = { items: MedicationOccurrence[]; serverNow: number; received: number };

export function CompanionReminders({ householdId, canManage, conversationBusy, onAccessChanged }: {
  householdId: string; canManage: boolean; conversationBusy: boolean; onAccessChanged?: () => void;
}) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [responding, setResponding] = useState<string | null>(null);
  const preference = "daylily-reminder-sound-" + householdId;
  const [sound, setSound] = useState(() => {
    try { return window.localStorage.getItem(preference) === "on"; } catch { return false; }
  });
  const request = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const toRead = useRef(new Set<string>());
  const { read, reading, stop, voiceNotice } = useReminderVoice();

  const refresh = useCallback(async () => {
    if (!mounted.current) return;
    request.current?.abort();
    if (document.visibilityState !== "visible") return;
    const controller = new AbortController();
    request.current = controller;
    const signal = controller.signal;
    let timedOut = false;
    const timeout = window.setTimeout(() => { timedOut = true; controller.abort(); }, 12_000);
    try {
      let today = await getMedicationToday(signal);
      const due = today.items.filter((item) => item.actionable && item.status === "due");
      for (const item of due) {
        if (signal.aborted || document.visibilityState !== "visible") return;
        try {
          await actOnMedication(item.id, "deliver", signal);
          if (!controller.signal.aborted) toRead.current.add(item.id);
        } catch (error) {
          // Another companion can win delivery, or the schedule can change.
          if (!(error instanceof HouseholdError && [404, 409, 410].includes(error.status))) throw error;
        }
      }
      if (due.length) today = await getMedicationToday(signal);
      if (controller.signal.aborted) return;
      const active = new Set(today.items.filter((item) => item.actionable && item.status === "delivered").map((item) => item.id));
      for (const id of toRead.current) if (!active.has(id)) toRead.current.delete(id);
      setSnapshot({ items: today.items, serverNow: today.server_now, received: performance.now() });
      setProblem("");
    } catch (error) {
      if (controller.signal.aborted && !timedOut) return;
      stop();
      setSnapshot(null);
      setProblem("Daylily couldn’t check your reminders. Trying again shortly.");
      if (error instanceof HouseholdError && [401, 403].includes(error.status)) onAccessChanged?.();
    } finally {
      window.clearTimeout(timeout);
    }
  }, [onAccessChanged, stop]);

  useEffect(() => {
    mounted.current = true;
    function visibilityChanged() {
      if (document.visibilityState === "visible") void refresh();
      else {
        request.current?.abort();
        stop();
        setSnapshot(null);
        setNotice("");
        toRead.current.clear();
      }
    }
    const initial = window.setTimeout(refresh, 0);
    const timer = window.setInterval(() => { if (document.visibilityState === "visible") void refresh(); }, 15_000);
    window.addEventListener("focus", visibilityChanged);
    document.addEventListener("visibilitychange", visibilityChanged);
    return () => {
      mounted.current = false;
      request.current?.abort();
      window.clearTimeout(initial);
      window.clearInterval(timer);
      window.removeEventListener("focus", visibilityChanged);
      document.removeEventListener("visibilitychange", visibilityChanged);
    };
  }, [refresh, stop]);

  useEffect(() => {
    if (!snapshot) return;
    const now = snapshot.serverNow + (performance.now() - snapshot.received) / 1000;
    const boundaries = snapshot.items.flatMap((item) => item.status === "upcoming" ? [item.due_at]
      : item.status === "delivered" && item.actionable ? [item.due_at + windowSeconds] : []);
    if (!boundaries.length) return;
    const boundary = Math.min(...boundaries);
    const timer = window.setTimeout(() => {
      if (document.visibilityState !== "visible") return;
      setSnapshot((current) => current && { ...current, items: current.items.filter((item) =>
        !(item.status === "upcoming" && item.due_at <= boundary) &&
        !(item.status === "delivered" && item.due_at + windowSeconds <= boundary)) });
      void refresh();
    }, Math.max(100, (boundary - now) * 1000 + 100));
    return () => window.clearTimeout(timer);
  }, [snapshot, refresh]);

  useEffect(() => {
    const active = snapshot?.items.filter((item) => item.actionable && item.status === "delivered") ?? [];
    if (reading && (conversationBusy || !active.some((item) => item.id === reading))) {
      stop();
    } else if (!reading && !conversationBusy) {
      const next = active.find((item) => toRead.current.has(item.id));
      if (!sound) toRead.current.clear();
      else if (next) {
        toRead.current.delete(next.id);
        void read(next);
      }
    }
  }, [snapshot, conversationBusy, sound, reading, read, stop]);

  async function respond(item: MedicationOccurrence, action: "acknowledge" | "decline") {
    stop();
    setResponding(item.id);
    try {
      await actOnMedication(item.id, action);
      setSnapshot((current) => current && { ...current, items: current.items.filter((row) => row.id !== item.id) });
      const verb = action === "acknowledge" ? "acknowledged" : "declined";
      setNotice("You " + verb + " the " + formatMedicationOccurrenceTime(item) + " reminder for " + item.name + ".");
      window.requestAnimationFrame(() => heading.current?.focus());
    } catch {
      setNotice("Your response couldn’t be saved. Check the current reminder and try again.");
    } finally {
      await refresh();
      setResponding(null);
    }
  }

  const active = snapshot?.items.filter((item) => item.actionable && item.status === "delivered") ?? [];
  const upcoming = snapshot?.items.filter((item) => item.status === "upcoming").sort((a, b) => a.due_at - b.due_at)[0];

  return <section className="companion-reminders" aria-labelledby="companion-reminders-heading">
    <div className="reminder-heading">
      <h2 id="companion-reminders-heading" tabIndex={-1} ref={heading}><Bell aria-hidden="true" /> Medication reminders</h2>
      {canManage && <Link className="household-link" href="/household/medications">Manage medications</Link>}
    </div>
    <div aria-live="polite" aria-atomic="true" className="sr-only">{active.map((item) => item.wording).join(" ")}</div>
    {active.map((item) => <article className="due-reminder" key={item.id} aria-label={item.name + " reminder"}>
      <h3>{item.name} · {formatMedicationOccurrenceTime(item)}</h3>
      <p className="reminder-wording">{item.wording}</p>
      <div className="reminder-actions">
        <Button className="utility-button" variant="secondary" disabled={!!responding} onClick={() => void respond(item, "acknowledge")}><Check aria-hidden="true" /> I heard you</Button>
        <Button className="utility-button" variant="outline" disabled={!!responding} onClick={() => void respond(item, "decline")}>Decline reminder</Button>
        <Button className="utility-button" variant="outline" disabled={conversationBusy} onClick={() => {
          toRead.current.delete(item.id);
          if (reading === item.id) stop(); else void read(item);
        }}>{reading === item.id ? <VolumeX aria-hidden="true" /> : <Volume2 aria-hidden="true" />}{reading === item.id ? "Stop reading" : "Read aloud"}</Button>
      </div>
    </article>)}
    {!active.length && <p>{problem || (upcoming ? "Next today · " + formatMedicationOccurrenceTime(upcoming) + " · " + upcoming.name
      : snapshot ? "No reminders coming up today." : "Checking today’s reminders…")}</p>}
    <label className="reminder-sound"><input type="checkbox" checked={sound} onChange={(event) => {
      const enabled = event.target.checked;
      setSound(enabled);
      if (!enabled) stop();
      try { window.localStorage.setItem(preference, enabled ? "on" : "off"); } catch { /* Valid for this page visit. */ }
    }} /> Read new reminders aloud on this device</label>
    {snapshot && (voiceNotice || notice) && <p role="status">{voiceNotice || notice}</p>}
  </section>;
}
