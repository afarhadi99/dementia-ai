"use client";

import { ArrowLeft, Bell, CalendarClock, Plus } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { localCalendarDate, MedicationFields, pairedDeviceNotice, readScheduleFields } from "@/components/household-medication-fields";
import { FormProblem, HouseholdEditor, HouseholdFrame, timeZoneLabel } from "@/components/household-shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { HouseholdError, householdErrorMessage } from "@/lib/household-api";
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

function MedicationToday({ today, onRefresh }: { today: Today; onRefresh: () => void }) {
  return <section className="household-card household-section" aria-labelledby="medication-today-title">
    <div className="household-section-head">
      <div>
        <h2 id="medication-today-title" tabIndex={-1}><Bell aria-hidden="true" /> Today</h2>
        <p>Delivery and responses for today’s reminders.</p>
      </div>
      <Button type="button" variant="outline" onClick={onRefresh}>Refresh today</Button>
    </div>
    {today.kind === "loading" && <p role="status">Loading today’s reminders…</p>}
    {today.kind === "error" && <FormProblem message={today.message} />}
    {today.kind === "open" && (today.items.length ? <ul className="household-list medication-today-list">
      {today.items.map((item) => <li key={item.id}>
        <div className="medication-item-heading">
          <div><h3>{item.name}</h3><p><time dateTime={new Date(item.due_at * 1000).toISOString()}>{formatMedicationOccurrenceTime(item)}</time></p></div>
          <Badge variant="secondary" className="medication-status" data-reminder-status={item.status}>{statusLabels[item.status]}</Badge>
        </div>
        <p className="medication-wording">{item.wording}</p>
      </li>)}
    </ul> : <p className="household-empty">No medication reminders scheduled for today.</p>)}
    <p className="medication-help">Acknowledged means the person said they saw or heard the reminder. Whether they took the medication is unknown.</p>
  </section>;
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

  return <li className="medication-schedule-item">
    <div className="medication-item-heading">
      <div><h3>{schedule.name}</h3><p>Daily at {schedule.times.map(displayTime).join(", ")} · {timeZoneLabel(schedule.timezone)}</p></div>
      <Badge variant="secondary" className="medication-status" data-reminder-status={schedule.paused ? "quiet" : undefined}>{status}</Badge>
    </div>
    <p className="medication-wording">{schedule.wording}</p>
    <div className="medication-schedule-meta">
      <p>Starts <time dateTime={schedule.start_date}>{displayDate(schedule.start_date)}</time>{schedule.end_date && <> · Ends <time dateTime={schedule.end_date}>{displayDate(schedule.end_date)}</time></>}</p>
      {schedule.quiet_start && schedule.quiet_end && <p>Quiet hours {displayTime(schedule.quiet_start)}–{displayTime(schedule.quiet_end)}</p>}
    </div>
    <div className="household-actions">
      <HouseholdEditor
        trigger={<Button variant="outline" aria-label={`Edit schedule for ${schedule.name}`}>Edit</Button>}
        title={`Edit ${schedule.name}`}
        description="Changes apply to future reminder times."
        focusHeading
        onSave={save}
      ><MedicationFields timezone={schedule.timezone} schedule={schedule} /></HouseholdEditor>
      <HouseholdEditor
        key={`pause-${schedule.version}`}
        trigger={<Button ref={pauseButton} variant="outline" aria-label={`${schedule.paused ? "Resume" : "Pause"} ${schedule.name}`}>{schedule.paused ? "Resume" : "Pause"}</Button>}
        title={`${schedule.paused ? "Resume" : "Pause"} ${schedule.name}?`}
        description={schedule.paused ? "Daylily will show this reminder at its next scheduled time within the active dates." : "Daylily will stop showing reminders from this schedule until you resume it."}
        saveLabel={schedule.paused ? "Resume schedule" : "Pause schedule"}
        onSave={togglePause}
      />
      <HouseholdEditor
        key={`remove-${schedule.version}`}
        trigger={<Button variant="ghost" aria-label={`Remove schedule for ${schedule.name}`}>Remove</Button>}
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

  return <HouseholdFrame actions={<Button asChild variant="outline"><Link href="/household"><ArrowLeft data-icon="inline-start" aria-hidden="true" /> Back to household</Link></Button>}>
    <header className="household-intro">
      <h1>Medication reminders</h1>
      <p>Set daily schedules and check whether today’s reminders reached the participant.</p>
    </header>
    <p className="sr-only" role="status">{notice}</p>

    {access.kind === "loading" && <p role="status">Opening medication reminders…</p>}
    {access.kind === "unavailable" && <section className="household-card household-section" aria-labelledby="medication-access-title">
      <h2 id="medication-access-title">Household access required</h2>
      <p>Sign in as the household owner or a caregiver to manage medication reminders.</p>
      <div><Button asChild><Link href="/setup?view=login">Sign in</Link></Button></div>
    </section>}
    {access.kind === "error" && <section className="household-card household-section" aria-label="Medication reminders unavailable">
      <FormProblem message={access.message} />
      <div><Button onClick={() => { setAccess({ kind: "loading" }); readSchedules(); }}>Try again</Button></div>
    </section>}

    {access.kind === "open" && <>
      <p className="medication-delivery-note">A reminder can appear while the companion is open, during the 15 minutes after its scheduled time.</p>
      <nav className="household-actions medication-section-links" aria-label="Medication reminders">
        <a className="household-link" href="#medication-today-title">Today</a>
        <a className="household-link" href="#medication-schedules-title">Schedules</a>
      </nav>
      <div className="medication-workspace">
        <MedicationToday today={today} onRefresh={() => readToday(true)} />
        <section className="household-card household-section" aria-labelledby="medication-schedules-title">
          <div className="household-section-head">
            <div><h2 id="medication-schedules-title" tabIndex={-1}><CalendarClock aria-hidden="true" /> Schedules</h2><p>{pairedDeviceNotice}</p></div>
            <HouseholdEditor
              trigger={<Button ref={addButton}><Plus data-icon="inline-start" aria-hidden="true" /> Add schedule</Button>}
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
            ><MedicationFields timezone={access.timezone} /></HouseholdEditor>
          </div>
          {access.schedules.length === 0 ? <p className="household-empty">No medication schedules yet.</p> : <ul className="household-list">
            {access.schedules.map((schedule) => <ScheduleItem key={schedule.id} schedule={schedule} onSave={save} onRemove={remove} onConflict={onConflict} />)}
          </ul>}
        </section>
      </div>
    </>}
  </HouseholdFrame>;
}
