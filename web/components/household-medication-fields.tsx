"use client";

import { Plus, Trash2 } from "lucide-react";
import { useId, useRef, useState } from "react";
import { CheckRow, fieldText, FormProblem, TextField, TimeZoneField, timeZoneLabel } from "@/components/household-shared";
import { checkboxClass, helpClass, labelClass, outlineActionClass, quietActionClass, textareaClass } from "@/components/household/ui";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel, FieldLegend, FieldSet } from "@/components/ui/field";
import { cn } from "@/lib/utils";
import { Textarea } from "@/components/ui/textarea";
import { HouseholdError } from "@/lib/household-api";
import { maxMedicationTimes, type MedicationSchedule } from "@/lib/medication-api";

export const pairedDeviceNotice = "The reminder wording will appear exactly as entered on the participant’s companion and any paired devices when profile sharing is on.";

export function localCalendarDate(timezone: string) {
  const format = new Intl.DateTimeFormat("en-CA", { timeZone: timezone, year: "numeric", month: "2-digit", day: "2-digit" });
  const parts = format.formatToParts(new Date());
  const value = (name: "year" | "month" | "day") => parts.find((part) => part.type === name)?.value;
  return `${value("year")}-${value("month")}-${value("day")}`;
}

export function readScheduleFields(fields: FormData) {
  const times = fields.getAll("times").map(String).sort();
  const wording = String(fields.get("wording") ?? "");
  const startDate = fieldText(fields, "start_date");
  const endDate = fieldText(fields, "end_date") || null;
  const quietStart = fieldText(fields, "quiet_start") || null;
  const quietEnd = fieldText(fields, "quiet_end") || null;
  const name = fieldText(fields, "name");

  if (!name || !wording.trim()) throw new HouseholdError(422, "Enter a name and the exact reminder wording.");
  if (times.some((time) => !time) || !times.length || new Set(times).size !== times.length) {
    throw new HouseholdError(422, "Set a different time for each daily reminder.");
  }
  if (endDate && endDate < startDate) throw new HouseholdError(422, "Choose an end date on or after the start date.");
  if ((quietStart || quietEnd) && (!quietStart || !quietEnd || quietStart === quietEnd)) {
    throw new HouseholdError(422, "Choose two different times for the start and end of quiet hours.");
  }

  return {
    name, wording, times, timezone: fieldText(fields, "timezone"),
    start_date: startDate, end_date: endDate, paused: fields.get("paused") === "true",
    quiet_start: quietStart, quiet_end: quietEnd,
  };
}

function TimeFields({ startingTimes }: { startingTimes: string[] }) {
  const duplicateHint = useId();
  const [times, setTimes] = useState(() => startingTimes.map((value, id) => ({ id, value })));
  const nextId = useRef(times.length);
  const inputs = useRef(new Map<number, HTMLInputElement>());
  const addButton = useRef<HTMLButtonElement>(null);
  const counts = new Map<string, number>();
  for (const { value } of times) {
    if (value) counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  const duplicates = [...counts.values()].some((count) => count > 1);

  function add() {
    const id = nextId.current++;
    setTimes((current) => [...current, { id, value: "" }]);
    window.requestAnimationFrame(() => inputs.current.get(id)?.focus());
  }

  function remove(id: number, index: number) {
    const next = times[index - 1] ?? times[index + 1];
    setTimes((current) => current.filter((time) => time.id !== id));
    window.requestAnimationFrame(() => (next ? inputs.current.get(next.id) : addButton.current)?.focus());
  }

  return <FieldSet className="medication-fieldset min-w-0 gap-3 rounded-2xl border border-border bg-background/50 p-4 sm:p-5">
    <FieldLegend className={cn(labelClass, "float-left mb-3 w-full text-lg")}>Daily reminder times</FieldLegend>
    <FieldGroup className="household-fields clear-both gap-4">
      {times.map(({ id, value }, index) => {
        const isDuplicate = (counts.get(value) ?? 0) > 1;
        return <div className="medication-time-row flex flex-wrap items-end gap-x-2 gap-y-1 [&>[data-slot=field]]:min-w-[min(9rem,100%)] [&>[data-slot=field]]:flex-[1_0_9rem]" key={id}>
          <TextField
            label={`Reminder time ${index + 1}`}
            type="time"
            name="times"
            value={value}
            required
            aria-invalid={isDuplicate || undefined}
            aria-describedby={isDuplicate ? duplicateHint : undefined}
            className="max-w-full min-w-0 aria-invalid:border-destructive"
            onChange={(event) => {
              const value = event.target.value;
              setTimes((current) => current.map((time) => time.id === id ? { ...time, value } : time));
            }}
            ref={(element) => {
              if (element) inputs.current.set(id, element);
              else inputs.current.delete(id);
            }}
          />
          {times.length > 1 && <Button type="button" variant="ghost" className={quietActionClass} aria-label={`Remove reminder time ${index + 1}`} onClick={() => remove(id, index)}>
            <Trash2 data-icon="inline-start" aria-hidden="true" /> Remove
          </Button>}
        </div>;
      })}
      {duplicates && <FieldError id={duplicateHint} className="text-[0.9375rem] font-bold">Choose a different time for each reminder.</FieldError>}
      <div className="grid justify-items-start gap-2">
        <Button type="button" variant="outline" className={outlineActionClass} ref={addButton} disabled={times.length >= maxMedicationTimes} onClick={add}>
          <Plus data-icon="inline-start" aria-hidden="true" /> Add another time
        </Button>
        {times.length >= maxMedicationTimes && <p className={cn("household-subtext", helpClass)}>You can set up to eight times per schedule.</p>}
      </div>
    </FieldGroup>
  </FieldSet>;
}

export function MedicationFields({ timezone, schedule }: { timezone: string; schedule?: MedicationSchedule }) {
  const [original] = useState(schedule);
  const [start, setStart] = useState(() => original?.start_date ?? localCalendarDate(timezone));
  const [quiet, setQuiet] = useState(Boolean(original?.quiet_start && original?.quiet_end));
  const wordingId = useId();
  const agreementId = useId();
  const quietId = useId();
  const hasNewVersion = Boolean(original && schedule && original.version !== schedule.version);

  return <FieldGroup className="household-fields medication-fields gap-6">
    {hasNewVersion && <FormProblem message="This schedule changed. Cancel and reopen it to review the latest version." />}
    {original && <>
      <input type="hidden" name="version" value={original.version} readOnly />
      <input type="hidden" name="paused" value={String(original.paused)} readOnly />
    </>}
    <TextField label="Medication name" name="name" defaultValue={original?.name} maxLength={80} description="This appears in the schedule and Today list." required />
    <Field className="gap-2">
      <FieldLabel htmlFor={wordingId} className={labelClass}>Exact reminder wording</FieldLabel>
      <Textarea id={wordingId} name="wording" defaultValue={original?.wording} maxLength={500} required aria-describedby={`${wordingId}-hint`} rows={3} className={textareaClass} />
      <FieldDescription id={`${wordingId}-hint`} className={helpClass}>{pairedDeviceNotice}</FieldDescription>
    </Field>
    <TimeFields startingTimes={original?.times ?? [""]} />
    {original ? <Field className="gap-1 rounded-2xl bg-muted/70 px-4 py-3">
      <input type="hidden" name="timezone" value={original.timezone} readOnly />
      <p><strong className="font-bold">Time zone</strong> {timeZoneLabel(original.timezone)}</p>
      <FieldDescription className={helpClass}>Times stay in the time zone set when this schedule was created.</FieldDescription>
    </Field> : <TimeZoneField defaultValue={timezone} description="Daily times and quiet hours follow this time zone." />}
    <div className="medication-field-pair grid gap-4 sm:grid-cols-2 [&_input]:min-w-0 [&_input]:max-w-full">
      <TextField label="Start date" name="start_date" type="date" value={start} onChange={(event) => setStart(event.target.value)} required />
      <TextField label="End date (optional)" name="end_date" type="date" min={start || undefined} defaultValue={original?.end_date ?? ""} />
    </div>
    <FieldSet className="medication-fieldset min-w-0 gap-3 rounded-2xl border border-border bg-background/50 p-4 sm:p-5">
      <FieldLegend className={cn(labelClass, "float-left mb-3 w-full text-lg")}>Quiet hours</FieldLegend>
      <FieldGroup className="household-fields clear-both gap-4">
        <Field className="medication-check min-h-11 items-center gap-3" orientation="horizontal">
          <input id={quietId} type="checkbox" className={cn(checkboxClass, "mt-0")} checked={quiet} onChange={(event) => setQuiet(event.target.checked)} />
          <FieldLabel htmlFor={quietId} className={cn(labelClass, "min-h-11 cursor-pointer items-center")}>Use quiet hours for this schedule</FieldLabel>
        </Field>
        {quiet && <>
          <p className={cn("household-subtext", helpClass)}>Reminders due during these hours are skipped. An earlier end time means quiet hours continue past midnight.</p>
          <div className="medication-field-pair grid gap-4 sm:grid-cols-2 [&_input]:min-w-0 [&_input]:max-w-full">
            <TextField label="Quiet hours start" name="quiet_start" type="time" defaultValue={original?.quiet_start ?? ""} required />
            <TextField label="Quiet hours end" name="quiet_end" type="time" defaultValue={original?.quiet_end ?? ""} required />
          </div>
        </>}
      </FieldGroup>
    </FieldSet>
    {!original && <CheckRow id={agreementId} name="paired_device_notice" required aria-describedby={`${wordingId}-hint`}
      className="medication-check" label="I approve this wording for the companion and its paired devices." />}
  </FieldGroup>;
}
