"use client";

import { ArrowLeft, Clock, Phone, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { fieldText, FormProblem, HouseholdEditor, HouseholdFrame, TextField, timeZoneLabel } from "@/components/household-shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { HouseholdError, householdErrorMessage } from "@/lib/household-api";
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

  return <FieldGroup className="household-fields">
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
    <Field className="household-check phone-check" orientation="horizontal">
      <input id={requestId} type="checkbox" name="requested_calls" defaultChecked={settings.requested_calls} aria-describedby={`${requestId}-hint`} />
      <div>
        <FieldLabel htmlFor={requestId}>Ask the participant about reminder calls</FieldLabel>
        <FieldDescription id={`${requestId}-hint`}>The participant gives permission using their keypad after verifying their phone number.</FieldDescription>
      </div>
    </Field>
    <div className="phone-time-fields">
      <TextField name="quiet_start" label="Quiet hours start" type="time" defaultValue={settings.quiet_start} required />
      <TextField name="quiet_end" label="Quiet hours end" type="time" defaultValue={settings.quiet_end} required />
    </div>
    <p className="household-subtext">Quiet hours use {timeZoneLabel(settings.timezone)} time. If the end time is earlier than the start, quiet hours continue past midnight.</p>
  </FieldGroup>;
}

function PhoneService({ settings }: { settings: PhoneSettings }) {
  const number = settings.configured && phoneNumberFormat.test(settings.companion_number ?? "") ? settings.companion_number : null;

  return <section className="household-card household-section" aria-labelledby="phone-service-title">
    <div className="household-section-head">
      <div><h2 id="phone-service-title"><Phone aria-hidden="true" /> Companion number</h2></div>
      <Badge variant="secondary" className="phone-status">{number ? "Configured" : settings.configured ? "Number unavailable" : "Simulation only"}</Badge>
    </div>
    {number ? <>
      <p id="companion-phone-number" className="phone-number" dir="ltr">{number}</p>
      {settings.number_last4 ? <ol className="phone-steps">
          <li>Call this number from the linked phone ending in {settings.number_last4}.</li>
          <li>Enter your six-digit PIN when prompted.</li>
          <li>If you requested reminder calls, follow the keypad prompts to choose whether to allow them.</li>
        </ol> : <p>Link the participant’s phone below before verifying it on a call.</p>}
      <div className="household-actions"><Button asChild><a href={`tel:${number}`} aria-describedby="companion-phone-number"><Phone data-icon="inline-start" aria-hidden="true" /> Call companion</a></Button></div>
    </> : <p>{settings.configured
      ? "The companion number is unavailable. Check this page again when phone setup is complete."
      : "This preview can save fictional setup details. Calls and phone verification require a configured Twilio number."}</p>}
    <p className="phone-subtext"><ShieldCheck aria-hidden="true" /> Twilio processes the call audio, transcripts, and approved details spoken on calls. Call recording is off in Daylily.</p>
  </section>;
}

function PhoneCallHistory({ settings, onRefresh }: { settings: PhoneSettings; onRefresh: () => void }) {
  return <section className="household-card household-section" aria-labelledby="phone-history-title">
    <div className="household-section-head">
      <div><h2 id="phone-history-title"><Clock aria-hidden="true" /> Recent calls</h2><p>Call outcomes in the household’s time zone.</p></div>
      <Button type="button" variant="outline" onClick={onRefresh}>Refresh status</Button>
    </div>
    {!settings.recent_calls.length ? <p className="household-empty">No recent calls.</p> : <ul className="household-list phone-history-list">
      {settings.recent_calls.map(({ status, created_at }, index) => {
        const date = new Date(created_at * 1000);
        const label = Object.hasOwn(statusLabels, status) ? statusLabels[status] : (status.replaceAll(/[_-]+/g, " ") || "Unknown");

        return <li key={`${created_at}-${status}-${index}`}>
          <time dateTime={date.toISOString()}>{phoneTimestamp(date, settings.timezone)}</time>
          <Badge variant="secondary" className="phone-status phone-call-status">{label}</Badge>
        </li>;
      })}
    </ul>}
  </section>;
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

  return <HouseholdFrame actions={<Button asChild variant="outline"><Link href={fromCompanion ? "/companion" : "/household"}><ArrowLeft data-icon="inline-start" aria-hidden="true" /> {fromCompanion ? "Back to companion" : "Back to household"}</Link></Button>}>
    <header className="household-intro">
      <h1>Phone settings</h1>
      <p>Link a phone to the companion and manage permission for reminder calls.</p>
    </header>
    <p className="sr-only" role="status">{notice}</p>
    {access.kind === "loading" && <p role="status">Opening phone settings…</p>}
    {access.kind === "unavailable" && <section className="household-card household-section" aria-label="Phone settings unavailable">
      <FormProblem message="Open phone settings from your household account or a paired companion with profile sharing on." />
      <div><Button asChild><Link href="/setup?view=login">Sign in</Link></Button></div>
    </section>}
    {access.kind === "error" && <section className="household-card household-section" aria-label="Phone settings unavailable">
      <FormProblem message={access.message} />
      <div><Button onClick={() => { setAccess({ kind: "loading" }); read(); }}>Try again</Button></div>
    </section>}

    {settings && <div className="phone-workspace">
      <PhoneService settings={settings} />
      <section className="household-card household-section" aria-labelledby="linked-phone-title">
        <div className="household-section-head">
          <div><h2 id="linked-phone-title" ref={linkedHeading} tabIndex={-1}>Linked phone</h2><p>{settings.number_last4 ? `Phone ending in ${settings.number_last4}` : "Choose the participant’s phone for verification."}</p></div>
          <Badge variant="secondary" className="phone-status">{verification}</Badge>
        </div>
        <dl className="household-summary phone-summary">
          <div><dt>Reminder-call permission</dt><dd>{calls}</dd></div>
          <div><dt>Live reminder calls</dt><dd>{availability}</dd></div>
          <div><dt>Quiet hours · {timeZoneLabel(settings.timezone)}</dt><dd>{phoneTime(settings.quiet_start)}–{phoneTime(settings.quiet_end)}</dd></div>
        </dl>
        {!settings.outbound_available && <p className="household-subtext">The operator must enable live reminder calling for the linked number.</p>}
        {!settings.can_manage && <p className="household-subtext">The household owner or a paired companion can change the linked phone and PIN.</p>}
        <div className="household-actions">
          {settings.can_manage && <HouseholdEditor
            trigger={<Button variant="outline">{settings.number_last4 ? "Edit phone settings" : "Link phone"}</Button>}
            title={settings.number_last4 ? "Edit phone settings" : "Link the participant’s phone"}
            description={settings.number_last4
              ? "Re-enter the phone number and choose a six-digit PIN. Each save resets verification and permission for reminder calls."
              : settings.configured ? "Save these settings, then verify using the linked phone." : "Use fictional setup details in this preview. Verification needs a configured companion number."}
            focusHeading
            saveLabel="Save phone settings"
            onSave={save}
          ><PhoneFields settings={settings} /></HouseholdEditor>}
          {settings.number_last4 && (settings.requested_calls || settings.outbound) && <HouseholdEditor
            trigger={<Button variant="outline">Pause reminder calls</Button>}
            title="Pause reminder calls?"
            description="Daylily will stop reminder calls. The phone stays linked for incoming calls to the companion."
            saveLabel="Pause calls"
            onSave={async () => { await pausePhoneCalls(); read("Reminder calls paused.", true); }}
          />}
          {settings.can_manage && settings.number_last4 && <HouseholdEditor
            trigger={<Button variant="ghost">Unlink phone</Button>}
            title="Unlink this phone?"
            description="This removes the linked phone’s verification and permission for reminder calls."
            saveLabel="Unlink phone"
            danger
            onSave={async () => { await unlinkPhone(); read("Phone unlinked.", true); }}
          />}
        </div>
      </section>
      <PhoneCallHistory settings={settings} onRefresh={() => read("Phone status refreshed.")} />
    </div>}
  </HouseholdFrame>;
}
