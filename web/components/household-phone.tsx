"use client";

import { ArrowLeft, Clock, Phone, RefreshCw, ShieldCheck, Smartphone } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { CheckRow, fieldText, FormProblem, HouseholdEditor, HouseholdFrame, TextField, timeZoneLabel } from "@/components/household-shared";
import { dangerQuietActionClass, EmptyNote, helpClass, ListRow, outlineActionClass, PageIntro, Panel, PanelHeader, primaryActionClass, StatusPill, type PillTone } from "@/components/household/ui";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { HouseholdError, householdErrorMessage } from "@/lib/household-api";
import { cn } from "@/lib/utils";
import { getPhoneSettings, pausePhoneCalls, phoneNumberFormat, phoneNumberPattern, savePhoneSettings, unlinkPhone, type PhoneSettings } from "@/lib/phone-api";

type Access = { kind: "loading" | "unavailable" } | { kind: "ready"; settings: PhoneSettings } | { kind: "error"; message: string };

const statusLabels: Record<string, string> = {
  queued: "Queued",
  initiated: "Started",
  ringing: "Ringing",
  "in-progress": "Connected",
  answered: "Answered",
  completed: "Completed",
  acknowledged: "Acknowledged",
  declined: "Declined",
  unanswered: "Unanswered",
  "no-answer": "No answer",
  busy: "Busy",
  failed: "Failed",
  canceled: "Canceled",
  unknown: "Outcome unknown",
};

const clockFormat = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: "UTC" });

function phoneTime(value: string) {
  return clockFormat.format(new Date(`2000-01-01T${value}:00Z`));
}

function phoneTimestamp(date: Date, timezone: string) {
  const format = new Intl.DateTimeFormat("en-CA", {
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
    hourCycle: "h23", timeZone: timezone, timeZoneName: "short",
  });
  const parts = format.formatToParts(date);
  const value = (name: Intl.DateTimeFormatPartTypes) => parts.find((part) => part.type === name)?.value;
  return `${value("year")}-${value("month")}-${value("day")} ${value("hour")}:${value("minute")} ${value("timeZoneName")}`;
}

function PhoneFields({ settings }: { settings: PhoneSettings }) {
  const requestId = useId();

  return <FieldGroup className="household-fields gap-5">
    <TextField
      label="Participant’s phone number"
      name="number"
      type="tel"
      inputMode="tel"
      autoComplete="off"
      pattern={phoneNumberPattern}
      placeholder="+14155550123"
      maxLength={16}
      description="Use + followed by the country code and phone number. The participant will call from this number to verify it."
      required
    />
    <TextField
      label="Six-digit phone PIN"
      name="pin"
      type="password"
      inputMode="numeric"
      autoComplete="off"
      pattern="[0-9]{6}"
      minLength={6}
      maxLength={6}
      description="Choose six digits that the participant can enter on their phone keypad."
      required
    />
    <CheckRow id={requestId} name="requested_calls" defaultChecked={settings.requested_calls} aria-describedby={`${requestId}-hint`}
      className="phone-check" label="Ask the participant about reminder calls"
      description="The participant gives permission using their keypad after verifying their phone number." descriptionId={`${requestId}-hint`} />
    <div className="phone-time-fields grid gap-4 sm:grid-cols-2 [&_input]:min-w-0 [&_input]:max-w-full">
      <TextField name="quiet_start" label="Quiet hours start" type="time" defaultValue={settings.quiet_start} required />
      <TextField name="quiet_end" label="Quiet hours end" type="time" defaultValue={settings.quiet_end} required />
    </div>
    <p className={cn("household-subtext", helpClass)}>Quiet hours use {timeZoneLabel(settings.timezone)} time. If the end time is earlier than the start, quiet hours continue past midnight.</p>
  </FieldGroup>;
}

function PhoneService({ settings }: { settings: PhoneSettings }) {
  const number = settings.configured && phoneNumberFormat.test(settings.companion_number ?? "") ? settings.companion_number : null;

  return <Panel className="grid content-start gap-6" aria-labelledby="phone-service-title">
    <PanelHeader
      id="phone-service-title"
      icon={Phone}
      title="Companion number"
      actions={<StatusPill tone={number ? "garden" : settings.configured ? "bloom" : "neutral"} className="phone-status">{number ? "Configured" : settings.configured ? "Number unavailable" : "Simulation only"}</StatusPill>}
    />
    {number ? <>
      <p id="companion-phone-number" className="phone-number font-display-soft text-[clamp(1.875rem,6vw,2.5rem)] font-medium leading-none tracking-[-0.02em] select-text [overflow-wrap:anywhere]" dir="ltr">{number}</p>
      {settings.number_last4 ? <ol className="phone-steps grid gap-3">
        {[
          `Call this number from the linked phone ending in ${settings.number_last4}.`,
          "Enter your six-digit PIN when prompted.",
          "If you requested reminder calls, follow the keypad prompts to choose whether to allow them.",
        ].map((step, index) => <li key={step} className="flex items-start gap-3">
          <span aria-hidden="true" className="grid size-7 shrink-0 place-items-center rounded-full bg-garden-soft text-[0.9375rem] font-bold text-primary">{index + 1}</span>
          <span className="pt-0.5">{step}</span>
        </li>)}
      </ol> : <p>Link the participant’s phone below before verifying it on a call.</p>}
      <div><Button asChild className={primaryActionClass}><a href={`tel:${number}`} aria-describedby="companion-phone-number"><Phone data-icon="inline-start" aria-hidden="true" /> Call companion</a></Button></div>
    </> : <EmptyNote>{settings.configured
      ? "The companion number is unavailable. Check this page again when phone setup is complete."
      : "This preview can save fictional setup details. Calls and phone verification require a configured Twilio number."}</EmptyNote>}
    <p className="phone-subtext flex items-start gap-2.5 border-t border-border pt-4 text-[0.9375rem] text-muted-foreground">
      <ShieldCheck aria-hidden="true" strokeWidth={1.75} className="mt-0.5 size-[1.125rem] shrink-0 text-primary" />
      <span>Twilio processes the call audio, transcripts, and approved details spoken on calls. Call recording is off in Daylily.</span>
    </p>
  </Panel>;
}

function PhoneCallHistory({ settings, onRefresh }: { settings: PhoneSettings; onRefresh: () => void }) {
  return <Panel className="grid gap-6 lg:col-span-2" aria-labelledby="phone-history-title">
    <PanelHeader
      id="phone-history-title"
      icon={Clock}
      title="Recent calls"
      description="Call outcomes in the household’s time zone."
      actions={<Button type="button" variant="outline" className={outlineActionClass} onClick={onRefresh}><RefreshCw data-icon="inline-start" aria-hidden="true" /> Refresh status</Button>}
    />
    {!settings.recent_calls.length ? <EmptyNote>No recent calls.</EmptyNote> : <ul className="household-list phone-history-list grid">
      {settings.recent_calls.map(({ status, created_at }, index) => {
        const date = new Date(created_at * 1000);
        const label = Object.hasOwn(statusLabels, status) ? statusLabels[status] : (status.replaceAll(/[_-]+/g, " ") || "Unknown");

        return <ListRow key={`${created_at}-${status}-${index}`}>
          <time dateTime={date.toISOString()} className="font-bold tabular-nums">{phoneTimestamp(date, settings.timezone)}</time>
          <StatusPill tone={callTone(status)} className="phone-status phone-call-status capitalize">{label}</StatusPill>
        </ListRow>;
      })}
    </ul>}
  </Panel>;
}

function callTone(status: string): PillTone {
  if (["completed", "acknowledged", "answered", "in-progress"].includes(status)) return "garden";
  if (["failed", "busy", "no-answer"].includes(status)) return "danger";
  if (["unanswered", "declined", "canceled"].includes(status)) return "bloom";
  return "neutral";
}

export function HouseholdPhone({ fromCompanion }: { fromCompanion: boolean }) {
  const [access, setAccess] = useState<Access>({ kind: "loading" });
  const [notice, setNotice] = useState("");
  const request = useRef<AbortController | null>(null);
  const linkedHeading = useRef<HTMLHeadingElement>(null);

  const read = useCallback((announce?: string, focusLinked = false) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    void getPhoneSettings(controller.signal).then((settings) => {
      if (controller.signal.aborted) return;
      setAccess({ kind: "ready", settings });
      if (announce) setNotice(announce);
      if (focusLinked) window.requestAnimationFrame(() => linkedHeading.current?.focus());
    }, (error: unknown) => {
      if (controller.signal.aborted) return;
      if (error instanceof HouseholdError && (error.status === 401 || error.status === 403)) setAccess({ kind: "unavailable" });
      else setAccess({ kind: "error", message: householdErrorMessage(error) });
    });
  }, []);

  useEffect(() => {
    function checkVisible() {
      if (document.visibilityState === "visible") read();
    }
    function clearWhenHidden() {
      request.current?.abort();
      setAccess({ kind: "loading" });
      setNotice("");
    }
    read();
    const poll = window.setInterval(checkVisible, 15_000);
    window.addEventListener("focus", checkVisible);
    window.addEventListener("pagehide", clearWhenHidden);
    window.addEventListener("pageshow", checkVisible);
    document.addEventListener("visibilitychange", checkVisible);
    return () => {
      request.current?.abort();
      window.clearInterval(poll);
      window.removeEventListener("focus", checkVisible);
      window.removeEventListener("pagehide", clearWhenHidden);
      window.removeEventListener("pageshow", checkVisible);
      document.removeEventListener("visibilitychange", checkVisible);
    };
  }, [read]);

  async function save(fields: FormData) {
    const number = fieldText(fields, "number");
    const pin = fieldText(fields, "pin");
    const quiet_start = fieldText(fields, "quiet_start");
    const quiet_end = fieldText(fields, "quiet_end");
    if (!phoneNumberFormat.test(number) || !/^[0-9]{6}$/.test(pin)) throw new HouseholdError(422, "Enter the complete phone number with country code and a six-digit PIN.");
    if (!quiet_start || !quiet_end || quiet_start === quiet_end) throw new HouseholdError(422, "Choose different start and end times for quiet hours.");
    await savePhoneSettings({ number, pin, requested_calls: fields.has("requested_calls"), quiet_start, quiet_end });
    read("Phone settings saved.");
  }

  const settings = access.kind === "ready" ? access.settings : null;
  const verification = !settings?.number_last4 ? "No phone linked" : settings.verified ? "Verified" : "Awaiting verification";
  const calls = settings?.outbound ? "Consent granted" : settings?.requested_calls ? "Requested, consent needed" : "Off";
  const availability = !settings?.outbound_available ? "Unavailable" : !settings.verified ? "Available after verification"
    : settings.outbound ? "On" : "Available with consent";

  return <HouseholdFrame actions={<Button asChild variant="outline" className={outlineActionClass}><Link href={fromCompanion ? "/companion" : "/household"}><ArrowLeft data-icon="inline-start" aria-hidden="true" /> {fromCompanion ? "Back to companion" : "Back to household"}</Link></Button>}>
    <PageIntro
      eyebrow={fromCompanion ? "Companion · Phone" : "Household · Phone"}
      title="Phone settings"
      description="Link a phone to the companion and manage permission for reminder calls."
    />
    <p className="sr-only" role="status">{notice}</p>
    {access.kind === "loading" && <p role="status" className="text-lg text-muted-foreground">Opening phone settings…</p>}
    {access.kind === "unavailable" && <Panel className="grid max-w-2xl justify-items-start gap-4" aria-label="Phone settings unavailable">
      <FormProblem message="Open phone settings from your household account or a paired companion with profile sharing on." />
      <Button asChild className={primaryActionClass}><Link href="/signin">Sign in</Link></Button>
    </Panel>}
    {access.kind === "error" && <Panel className="grid max-w-2xl justify-items-start gap-4" aria-label="Phone settings unavailable">
      <FormProblem message={access.message} />
      <Button className={primaryActionClass} onClick={() => { setAccess({ kind: "loading" }); read(); }}>Try again</Button>
    </Panel>}

    {settings && <div className="phone-workspace grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)] lg:gap-8">
      <PhoneService settings={settings} />
      <Panel className="grid content-start gap-6" aria-labelledby="linked-phone-title">
        <PanelHeader
          id="linked-phone-title"
          headingRef={linkedHeading}
          focusable
          icon={Smartphone}
          title="Linked phone"
          description={settings.number_last4 ? `Phone ending in ${settings.number_last4}` : "Choose the participant’s phone for verification."}
          actions={<StatusPill tone={settings.verified ? "garden" : settings.number_last4 ? "sun" : "neutral"} className="phone-status">{verification}</StatusPill>}
        />
        <dl className="household-summary phone-summary grid rounded-2xl bg-background/70 px-4">
          {[
            ["Reminder-call permission", calls],
            ["Live reminder calls", availability],
            [`Quiet hours · ${timeZoneLabel(settings.timezone)}`, `${phoneTime(settings.quiet_start)}–${phoneTime(settings.quiet_end)}`],
          ].map(([term, detail]) => <div key={term} className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-6 gap-y-0.5 border-t border-border py-3.5 first:border-t-0">
            <dt className="text-muted-foreground">{term}</dt>
            <dd className="font-bold leading-snug [overflow-wrap:anywhere]">{detail}</dd>
          </div>)}
        </dl>
        {!settings.outbound_available && <p className="household-subtext text-[0.9375rem] text-muted-foreground">The operator must enable live reminder calling for the linked number.</p>}
        {!settings.can_manage && <p className="household-subtext text-[0.9375rem] text-muted-foreground">The household owner or a paired companion can change the linked phone and PIN.</p>}
        {(settings.can_manage || (settings.number_last4 && (settings.requested_calls || settings.outbound))) && <div className="household-actions flex flex-wrap gap-2 border-t border-border pt-5">
          {settings.can_manage && <HouseholdEditor
            trigger={<Button variant={settings.number_last4 ? "outline" : "default"} className={settings.number_last4 ? outlineActionClass : primaryActionClass}>{settings.number_last4 ? "Edit phone settings" : "Link phone"}</Button>}
            title={settings.number_last4 ? "Edit phone settings" : "Link the participant’s phone"}
            description={settings.number_last4
              ? "Re-enter the phone number and choose a six-digit PIN. Each save resets verification and permission for reminder calls."
              : settings.configured ? "Save these settings, then verify using the linked phone." : "Use fictional setup details in this preview. Verification needs a configured companion number."}
            focusHeading
            saveLabel="Save phone settings"
            onSave={save}
          ><PhoneFields settings={settings} /></HouseholdEditor>}
          {settings.number_last4 && (settings.requested_calls || settings.outbound) && <HouseholdEditor
            trigger={<Button variant="outline" className={outlineActionClass}>Pause reminder calls</Button>}
            title="Pause reminder calls?"
            description="Daylily will stop reminder calls. The phone stays linked for incoming calls to the companion."
            saveLabel="Pause calls"
            onSave={async () => { await pausePhoneCalls(); read("Reminder calls paused.", true); }}
          />}
          {settings.can_manage && settings.number_last4 && <HouseholdEditor
            trigger={<Button variant="ghost" className={dangerQuietActionClass}>Unlink phone</Button>}
            title="Unlink this phone?"
            description="This removes the linked phone’s verification and permission for reminder calls."
            saveLabel="Unlink phone"
            danger
            onSave={async () => { await unlinkPhone(); read("Phone unlinked.", true); }}
          />}
        </div>}
      </Panel>
      <PhoneCallHistory settings={settings} onRefresh={() => read("Phone status refreshed.")} />
    </div>}
  </HouseholdFrame>;
}
