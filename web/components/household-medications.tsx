"use client";

import { ArrowLeft, Bell, CalendarClock, Clock, Info, Pause, Pencil, Play, Plus, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { localCalendarDate, MedicationFields, pairedDeviceNotice, readScheduleFields } from "@/components/household-medication-fields";
import { FormProblem, HouseholdEditor, HouseholdFrame, timeZoneLabel } from "@/components/household-shared";
import { Callout, dangerQuietActionClass, EmptyNote, outlineActionClass, PageIntro, Panel, PanelHeader, primaryActionClass, StatusPill, type PillTone } from "@/components/household/ui";
import { Button } from "@/components/ui/button";
import { HouseholdError, householdErrorMessage } from "@/lib/household-api";
import { cn } from "@/lib/utils";
import {
  createMedicationSchedule, editMedicationSchedule, formatMedicationOccurrenceTime, getMedicationSchedules,
  getMedicationToday, removeMedicationSchedule, type MedicationOccurrence, type MedicationOccurrenceStatus,
  type MedicationSchedule,
} from "@/lib/medication-api";

type ScheduleAccess = { kind: "loading" | "unavailable" } | { kind: "open"; schedules: MedicationSchedule[]; timezone: string } | { kind: "error"; message: string };
type Today = { kind: "loading" } | { kind: "open"; items: MedicationOccurrence[] } | { kind: "error"; message: string };

const statusLabels = {
  upcoming: "Upcoming",
  due: "Due now",
  delivered: "Delivered",
  acknowledged: "Acknowledged",
  declined: "Declined",
  unanswered: "Unanswered",
  failed: "Delivery failed",
  quiet: "Skipped for quiet hours",
} satisfies Record<MedicationOccurrenceStatus, string>;

const statusTones = {
  upcoming: "neutral",
  due: "sun",
  delivered: "garden",
  acknowledged: "solid",
  declined: "outline",
  unanswered: "bloom",
  failed: "danger",
  quiet: "neutral",
} satisfies Record<MedicationOccurrenceStatus, PillTone>;

const dateFormatter = new Intl.DateTimeFormat("en-US", { dateStyle: "medium", timeZone: "UTC" });
const timeFormatter = new Intl.DateTimeFormat("en-US", { timeStyle: "short", timeZone: "UTC" });

function displayDate(value: string) {
  return dateFormatter.format(new Date(`${value}T00:00:00Z`));
}

function displayTime(value: string) {
  return timeFormatter.format(new Date(`2000-01-01T${value}:00Z`));
}

function accessDenied(error: unknown) {
  return error instanceof HouseholdError && (error.status === 401 || error.status === 403);
}

function Wording({ children }: { children: string }) {
  return <blockquote className="medication-wording rounded-xl border-l-4 border-bloom/70 bg-background/70 px-4 py-3 font-heading text-[1.0625rem] leading-relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">{children}</blockquote>;
}

function MedicationToday({ today, onRefresh }: { today: Today; onRefresh: () => void }) {
  return <Panel className="grid content-start gap-6" aria-labelledby="medication-today-title">
    <PanelHeader
      id="medication-today-title"
      focusable
      icon={Bell}
      title="Today"
      description="Delivery and responses for today’s reminders."
      actions={<Button type="button" variant="outline" className={outlineActionClass} onClick={onRefresh}><RefreshCw data-icon="inline-start" aria-hidden="true" /> Refresh today</Button>}
    />
    {today.kind === "loading" && <p role="status" className="text-muted-foreground">Loading today’s reminders…</p>}
    {today.kind === "error" && <FormProblem message={today.message} />}
    {today.kind === "open" && (today.items.length ? <ul className="household-list medication-today-list relative grid gap-5 before:absolute before:top-3 before:bottom-3 before:left-[0.4375rem] before:w-0.5 before:rounded-full before:bg-border">
      {today.items.map((item) => <li key={item.id} className="relative grid gap-2.5 pl-8">
        <span aria-hidden="true" className={cn("absolute top-1.5 left-0 size-4 rounded-full border-[3px] border-card",
          item.status === "acknowledged" ? "bg-primary" : item.status === "due" ? "bg-sun" : item.status === "failed" || item.status === "unanswered" ? "bg-bloom" : "bg-input/60")} />
        <div className="medication-item-heading flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <div className="min-w-0">
            <p className="font-bold text-primary"><time dateTime={new Date(item.due_at * 1000).toISOString()}>{formatMedicationOccurrenceTime(item)}</time></p>
            <h3 className="font-heading text-xl font-semibold leading-snug">{item.name}</h3>
          </div>
          <StatusPill tone={statusTones[item.status]} className="medication-status" data-reminder-status={item.status}>{statusLabels[item.status]}</StatusPill>
        </div>
        <Wording>{item.wording}</Wording>
      </li>)}
    </ul> : <EmptyNote>No medication reminders scheduled for today.</EmptyNote>)}
    <p className="medication-help border-t border-border pt-4 text-[0.9375rem] text-muted-foreground">Acknowledged means the person said they saw or heard the reminder. Whether they took the medication is unknown.</p>
  </Panel>;
}

function ScheduleItem({ schedule, onSave, onRemove, onConflict }: {
  schedule: MedicationSchedule;
  onSave: (schedule: MedicationSchedule, message: string) => void;
  onRemove: (id: string) => void;
  onConflict: (error: unknown) => void;
}) {
  const pauseButton = useRef<HTMLButtonElement>(null);
  const today = localCalendarDate(schedule.timezone);
  const status = schedule.paused ? "Paused" : schedule.end_date && schedule.end_date < today ? "Ended"
    : schedule.start_date > today ? "Scheduled" : "Active";

  async function save(fields: FormData) {
    const data = readScheduleFields(fields);
    try {
      onSave(await editMedicationSchedule(schedule.id, { ...data, version: Number(fields.get("version")) }), "Medication schedule updated.");
    } catch (error) {
      onConflict(error);
      throw error;
    }
  }

  async function togglePause() {
    const { id, ...data } = schedule;
    try {
      onSave(await editMedicationSchedule(id, { ...data, paused: !data.paused }), data.paused ? "Medication schedule resumed." : "Medication schedule paused.");
      window.requestAnimationFrame(() => pauseButton.current?.focus());
    } catch (error) {
      onConflict(error);
      throw error;
    }
  }

  return <li className={cn("medication-schedule-item grid min-w-0 gap-4 rounded-2xl border border-border bg-background/60 p-4 sm:p-5", schedule.paused && "bg-muted/60")}>
    <div className="medication-item-heading flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
      <div className="min-w-0">
        <h3 className="font-heading text-[1.375rem] font-semibold leading-tight">{schedule.name}</h3>
        <p className="mt-1 text-[0.9375rem] text-muted-foreground">Daily · {timeZoneLabel(schedule.timezone)} time</p>
      </div>
      <StatusPill tone={schedule.paused ? "neutral" : status === "Active" ? "garden" : "outline"} className="medication-status" data-reminder-status={schedule.paused ? "quiet" : undefined}>{status}</StatusPill>
    </div>
    <ul aria-label="Reminder times" className="flex flex-wrap gap-2">
      {schedule.times.map((time) => <li key={time} className="inline-flex items-center gap-1.5 rounded-full bg-garden-soft px-3 py-1 font-bold text-primary">
        <Clock aria-hidden="true" strokeWidth={1.75} className="size-4" />{displayTime(time)}
      </li>)}
    </ul>
    <Wording>{schedule.wording}</Wording>
    <div className="medication-schedule-meta grid gap-0.5 text-[0.9375rem] text-muted-foreground">
      <p>Starts <time dateTime={schedule.start_date}>{displayDate(schedule.start_date)}</time>{schedule.end_date && <> · Ends <time dateTime={schedule.end_date}>{displayDate(schedule.end_date)}</time></>}</p>
      {schedule.quiet_start && schedule.quiet_end && <p>Quiet hours {displayTime(schedule.quiet_start)}–{displayTime(schedule.quiet_end)}</p>}
    </div>
    <div className="household-actions flex flex-wrap gap-2 border-t border-border pt-4">
      <HouseholdEditor
        trigger={<Button variant="outline" className={outlineActionClass} aria-label={`Edit schedule for ${schedule.name}`}><Pencil data-icon="inline-start" aria-hidden="true" /> Edit</Button>}
        title={`Edit ${schedule.name}`}
        description="Changes apply to future reminder times."
        focusHeading
        onSave={save}
      ><MedicationFields timezone={schedule.timezone} schedule={schedule} /></HouseholdEditor>
      <HouseholdEditor
        key={`pause-${schedule.version}`}
        trigger={<Button ref={pauseButton} variant="outline" className={outlineActionClass} aria-label={`${schedule.paused ? "Resume" : "Pause"} ${schedule.name}`}>{schedule.paused ? <Play data-icon="inline-start" aria-hidden="true" /> : <Pause data-icon="inline-start" aria-hidden="true" />} {schedule.paused ? "Resume" : "Pause"}</Button>}
        title={`${schedule.paused ? "Resume" : "Pause"} ${schedule.name}?`}
        description={schedule.paused ? "Daylily will show this reminder at its next scheduled time within the active dates." : "Daylily will stop showing reminders from this schedule until you resume it."}
        saveLabel={schedule.paused ? "Resume schedule" : "Pause schedule"}
        onSave={togglePause}
      />
      <HouseholdEditor
        key={`remove-${schedule.version}`}
        trigger={<Button variant="ghost" className={dangerQuietActionClass} aria-label={`Remove schedule for ${schedule.name}`}>Remove</Button>}
        title={`Remove ${schedule.name}?`}
        description="This stops any future reminders from this schedule."
        saveLabel="Remove schedule"
        danger
        onSave={async () => {
          try {
            await removeMedicationSchedule(schedule.id, schedule.version);
            onRemove(schedule.id);
          } catch (error) {
            onConflict(error);
            throw error;
          }
        }}
      />
    </div>
  </li>;
}

export function HouseholdMedications() {
  const [access, setAccess] = useState<ScheduleAccess>({ kind: "loading" });
  const [today, setToday] = useState<Today>({ kind: "loading" });
  const [notice, setNotice] = useState("");
  const scheduleRequest = useRef<AbortController | null>(null);
  const todayRequest = useRef<AbortController | null>(null);
  const canReadToday = useRef(false);
  const addButton = useRef<HTMLButtonElement>(null);

  const clearPrivateState = useCallback((kind: "loading" | "unavailable") => {
    scheduleRequest.current?.abort();
    todayRequest.current?.abort();
    canReadToday.current = false;
    setAccess({ kind });
    setToday({ kind: "loading" });
    setNotice("");
  }, []);

  const readToday = useCallback((announce = false) => {
    if (!canReadToday.current) return;
    todayRequest.current?.abort();
    const request = new AbortController();
    todayRequest.current = request;
    void getMedicationToday(request.signal).then(({ items }) => {
      if (request.signal.aborted) return;
      setToday({ kind: "open", items: [...items].sort((left, right) => left.due_at - right.due_at) });
      if (announce) setNotice("Today’s reminders refreshed.");
    }, (error: unknown) => {
      if (request.signal.aborted) return;
      if (accessDenied(error)) clearPrivateState("unavailable");
      else setToday({ kind: "error", message: householdErrorMessage(error) });
    });
  }, [clearPrivateState]);

  const readSchedules = useCallback(() => {
    scheduleRequest.current?.abort();
    const request = new AbortController();
    scheduleRequest.current = request;
    void getMedicationSchedules(request.signal).then((data) => {
      if (request.signal.aborted) return;
      canReadToday.current = true;
      setAccess({ kind: "open", ...data });
      readToday();
    }, (error: unknown) => {
      if (request.signal.aborted) return;
      if (accessDenied(error)) clearPrivateState("unavailable");
      else setAccess({ kind: "error", message: householdErrorMessage(error) });
    });
  }, [clearPrivateState, readToday]);

  useEffect(() => {
    function onFocus() {
      if (document.visibilityState === "visible") readSchedules();
    }
    function onShow(event: PageTransitionEvent) {
      if (event.persisted) onFocus();
    }
    function onHide() { clearPrivateState("loading"); }
    readSchedules();
    window.addEventListener("focus", onFocus);
    window.addEventListener("pagehide", onHide);
    window.addEventListener("pageshow", onShow);
    document.addEventListener("visibilitychange", onFocus);
    const timer = window.setInterval(onFocus, 15_000);
    return () => {
      scheduleRequest.current?.abort();
      todayRequest.current?.abort();
      window.removeEventListener("focus", onFocus);
      window.removeEventListener("pagehide", onHide);
      window.removeEventListener("pageshow", onShow);
      document.removeEventListener("visibilitychange", onFocus);
      window.clearInterval(timer);
    };
  }, [clearPrivateState, readSchedules]);

  function changeSchedules(update: (previous: MedicationSchedule[]) => MedicationSchedule[], message: string) {
    scheduleRequest.current?.abort();
    setAccess((previous) => previous.kind === "open" ? { ...previous, schedules: update(previous.schedules) } : previous);
    setNotice(message);
    readToday();
  }

  function save(schedule: MedicationSchedule, message: string) {
    changeSchedules((previous) => previous.some(({ id }) => id === schedule.id)
      ? previous.map((item) => item.id === schedule.id ? schedule : item)
      : [...previous, schedule], message);
  }

  function remove(id: string) {
    changeSchedules((previous) => previous.filter((schedule) => schedule.id !== id), "Medication schedule removed.");
    window.requestAnimationFrame(() => addButton.current?.focus());
  }

  function onConflict(error: unknown) {
    if (accessDenied(error)) clearPrivateState("unavailable");
    if (error instanceof HouseholdError && (error.status === 404 || error.status === 409)) readSchedules();
  }

  return <HouseholdFrame actions={<Button asChild variant="outline" className={outlineActionClass}><Link href="/household"><ArrowLeft data-icon="inline-start" aria-hidden="true" /> Back to household</Link></Button>}>
    <PageIntro
      eyebrow="Household · Reminders"
      title="Medication reminders"
      description="Set daily schedules and check whether today’s reminders reached the participant."
    />
    <p className="sr-only" role="status">{notice}</p>

    {access.kind === "loading" && <p role="status" className="text-lg text-muted-foreground">Opening medication reminders…</p>}
    {access.kind === "unavailable" && <Panel className="grid max-w-2xl justify-items-start gap-4" aria-labelledby="medication-access-title">
      <h2 id="medication-access-title" className="font-heading text-[1.75rem] font-semibold leading-tight">Household access required</h2>
      <p className="text-muted-foreground">Sign in as the household owner or a caregiver to manage medication reminders.</p>
      <Button asChild className={primaryActionClass}><Link href="/signin">Sign in</Link></Button>
    </Panel>}
    {access.kind === "error" && <Panel className="grid max-w-2xl justify-items-start gap-4" aria-label="Medication reminders unavailable">
      <FormProblem message={access.message} />
      <Button className={primaryActionClass} onClick={() => { setAccess({ kind: "loading" }); readSchedules(); }}>Try again</Button>
    </Panel>}

    {access.kind === "open" && <div className="grid gap-6">
      <Callout icon={Info} className="medication-delivery-note">A reminder can appear while the companion is open, during the 15 minutes after its scheduled time.</Callout>
      <nav className="medication-section-links flex flex-wrap gap-x-6 gap-y-1 lg:hidden" aria-label="Medication reminders">
        <a className="inline-flex min-h-11 items-center font-bold text-primary underline underline-offset-4" href="#medication-today-title">Today</a>
        <a className="inline-flex min-h-11 items-center font-bold text-primary underline underline-offset-4" href="#medication-schedules-title">Schedules</a>
      </nav>
      <div className="medication-workspace grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)] lg:gap-8">
        <MedicationToday today={today} onRefresh={() => readToday(true)} />
        <Panel className="grid content-start gap-6" aria-labelledby="medication-schedules-title">
          <PanelHeader
            id="medication-schedules-title"
            focusable
            icon={CalendarClock}
            title="Schedules"
            description={pairedDeviceNotice}
            actions={<HouseholdEditor
              trigger={<Button ref={addButton} className={primaryActionClass}><Plus data-icon="inline-start" aria-hidden="true" /> Add schedule</Button>}
              title="Add a medication schedule"
              description="Choose the approved wording and when the companion should show it."
              saveLabel="Add schedule"
              focusHeading
              onSave={async (fields) => {
                if (!fields.has("paired_device_notice")) throw new HouseholdError(422, "Approve the wording for the companion and paired devices before saving.");
                try {
                  save(await createMedicationSchedule({ ...readScheduleFields(fields), paired_device_notice: true }), "Medication schedule added.");
                } catch (error) {
                  onConflict(error);
                  throw error;
                }
              }}
            ><MedicationFields timezone={access.timezone} /></HouseholdEditor>}
          />
          {access.schedules.length === 0 ? <EmptyNote>No medication schedules yet.</EmptyNote> : <ul className="household-list grid gap-4">
            {access.schedules.map((schedule) => <ScheduleItem key={schedule.id} schedule={schedule} onSave={save} onRemove={remove} onConflict={onConflict} />)}
          </ul>}
        </Panel>
      </div>
    </div>}
  </HouseholdFrame>;
}
