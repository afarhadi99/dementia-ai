"use client";

import Link from "next/link";
import { Bell, Check, Volume2, VolumeX } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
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

  const due = active.length > 0;
  const actionButton = "h-auto min-h-14 gap-2 rounded-xl px-5 py-2 text-lg font-bold whitespace-normal [&_svg:not([class*='size-'])]:size-5";

  return <section aria-labelledby="companion-reminders-heading" data-due={due || undefined}
    className={cn("mb-6 rounded-3xl border px-5 py-5 [overflow-wrap:anywhere] md:px-8 md:py-6",
      due ? "border-bloom/40 bg-bloom-soft/60 shadow-[0_1.5rem_3rem_-2rem_rgb(165_67_26/0.45)]" : "bg-card")}>
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
      <h2 id="companion-reminders-heading" tabIndex={-1} ref={heading} className="flex items-center gap-3 rounded-md text-2xl font-semibold md:text-[1.75rem]">
        <span aria-hidden="true" className={cn("grid size-11 shrink-0 place-items-center rounded-full", due ? "bg-card text-bloom-ink" : "bg-garden-soft text-primary")}>
          <Bell className="size-5" strokeWidth={1.75} aria-hidden="true" />
        </span>
        Medication reminders
      </h2>
      {canManage && <Link className="inline-flex min-h-12 items-center rounded-md px-1 font-bold text-primary underline decoration-primary/40 underline-offset-4 hover:decoration-primary" href="/household/medications">Manage medications</Link>}
    </div>
    <div aria-live="polite" aria-atomic="true" className="sr-only">{active.map((item) => item.wording).join(" ")}</div>
    {active.map((item) => <article className="mt-5 rounded-2xl border border-bloom/30 bg-card p-5 md:p-7" key={item.id} aria-label={item.name + " reminder"}>
      <h3 className="text-2xl font-semibold md:text-[1.75rem]">{item.name} · {formatMedicationOccurrenceTime(item)}</h3>
      <p className="mt-2 text-xl leading-relaxed whitespace-pre-wrap md:text-2xl">{item.wording}</p>
      <div className="mt-6 grid gap-3 sm:grid-cols-[1.4fr_1fr_1fr]">
        <Button className={cn(actionButton, "hover:bg-primary/90")} disabled={!!responding} onClick={() => void respond(item, "acknowledge")}><Check strokeWidth={1.75} aria-hidden="true" /> I heard you</Button>
        <Button className={cn(actionButton, "bg-card")} variant="outline" disabled={!!responding} onClick={() => void respond(item, "decline")}>Decline reminder</Button>
        <Button className={cn(actionButton, "bg-card")} variant="outline" disabled={conversationBusy} onClick={() => {
          toRead.current.delete(item.id);
          if (reading === item.id) stop(); else void read(item);
        }}>{reading === item.id ? <VolumeX strokeWidth={1.75} aria-hidden="true" /> : <Volume2 strokeWidth={1.75} aria-hidden="true" />}{reading === item.id ? "Stop reading" : "Read aloud"}</Button>
      </div>
    </article>)}
    {!active.length && <p className="mt-2 text-lg text-muted-foreground">{problem || (upcoming ? "Next today · " + formatMedicationOccurrenceTime(upcoming) + " · " + upcoming.name
      : snapshot ? "No reminders coming up today." : "Checking today’s reminders…")}</p>}
    <label className="mt-3 inline-flex min-h-12 cursor-pointer items-center gap-3 text-lg"><input type="checkbox" className="size-6 shrink-0 cursor-pointer accent-primary" checked={sound} onChange={(event) => {
      const enabled = event.target.checked;
      setSound(enabled);
      if (!enabled) stop();
      try { window.localStorage.setItem(preference, enabled ? "on" : "off"); } catch { /* Valid for this page visit. */ }
    }} /> Read new reminders aloud on this device</label>
    {snapshot && (voiceNotice || notice) && <p role="status" className="mt-2 text-lg font-semibold">{voiceNotice || notice}</p>}
  </section>;
}
