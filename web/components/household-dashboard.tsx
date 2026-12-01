"use client";

import { ArrowRight, CalendarClock, KeyRound, Laptop, LogOut, Phone, PhoneCall, ShieldCheck, UserRound, UserRoundPlus, UsersRound } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { LogoMark } from "@/components/brand/logo";
import { HouseholdAccess } from "@/components/household-access";
import { contactLimit, HouseholdContacts } from "@/components/household-contacts";
import { HouseholdPeople } from "@/components/household-people";
import { consentDescription, consentTitle, fieldText, FormProblem, HouseholdEditor, HouseholdFrame, ProfileConsent, ProfileFields, timeZoneLabel } from "@/components/household-shared";
import { actionClass, outlineActionClass, PageIntro, Panel, PanelHeader, primaryActionClass, StatusPill, SwitchGlyph } from "@/components/household/ui";
import { Button } from "@/components/ui/button";
import { getHousehold, householdApi, householdErrorMessage, type FamilyMember, type HouseholdState } from "@/lib/household-api";
import { cn } from "@/lib/utils";

function EntryCard({ id, icon: Icon, title, description, href, label }: {
  id: string;
  icon: typeof Phone;
  title: string;
  description: string;
  href: string;
  label: string;
}) {
  return (
    <Panel aria-labelledby={id} className="group flex flex-col gap-5 transition-shadow hover:shadow-[0_1px_0_rgb(23_35_28/0.03),0_22px_44px_-26px_rgb(23_35_28/0.45)]">
      <div className="flex items-start gap-4">
        <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-bloom-soft text-accent-foreground">
          <Icon aria-hidden="true" strokeWidth={1.75} className="size-6" />
        </span>
        <div className="min-w-0">
          <h2 id={id} className="font-heading text-[1.5rem] font-semibold leading-tight">{title}</h2>
          <p className="mt-1.5 text-muted-foreground">{description}</p>
        </div>
      </div>
      <div className="mt-auto">
        <Button asChild variant="outline" className={outlineActionClass}>
          <Link href={href}>{label} <ArrowRight data-icon="inline-end" aria-hidden="true" className="transition-transform group-hover:translate-x-0.5" /></Link>
        </Button>
      </div>
    </Panel>
  );
}

export function HouseholdDashboard() {
  const [state, setState] = useState<HouseholdState | null>(null);
  const [reading, setReading] = useState(true);
  const [signingOut, setSigningOut] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const activeRead = useRef<AbortController | null>(null);

  const read = useCallback((announce = false) => {
    activeRead.current?.abort();
    const request = new AbortController();
    activeRead.current = request;
    void getHousehold(request.signal).then((updated) => {
      if (request.signal.aborted) return;
      if (updated?.role === "device") {
        window.location.replace("/companion");
        return;
      }
      setState(updated);
      setProblem("");
      if (announce) setNotice("Household updated.");
    }, (error: unknown) => {
      if (!request.signal.aborted) setProblem(householdErrorMessage(error));
    }).finally(() => {
      if (!request.signal.aborted) setReading(false);
    });
  }, []);

  useEffect(() => {
    void read();
    const checkOnReturn = () => {
      if (document.visibilityState === "visible") void read();
    };
    const checkRestoredPage = (event: PageTransitionEvent) => {
      if (event.persisted) void read();
    };
    document.addEventListener("visibilitychange", checkOnReturn);
    window.addEventListener("pageshow", checkRestoredPage);
    return () => {
      activeRead.current?.abort();
      document.removeEventListener("visibilitychange", checkOnReturn);
      window.removeEventListener("pageshow", checkRestoredPage);
    };
  }, [read]);

  function update(change: (current: HouseholdState) => HouseholdState, message: string) {
    activeRead.current?.abort();
    setState((current) => current ? change(current) : current);
    setNotice(message);
    setProblem("");
  }

  function upsertMember(member: FamilyMember, message: string) {
    update((current) => ({
      ...current,
      family: current.family.some(({ id }) => id === member.id)
        ? current.family.map((item) => item.id === member.id ? member : item)
        : [...current.family, member],
    }), message);
  }

  async function signOut() {
    setSigningOut(true);
    try {
      await householdApi.logout();
      setState(null);
      window.location.replace("/signin");
    } catch (error) {
      setProblem(householdErrorMessage(error));
      setSigningOut(false);
    }
  }

  const name = state?.profile.preferred_name;
  const contacts = state?.contacts ?? [];
  const sections = state ? [
    { href: "#participant-title", label: "Profile & sharing", icon: UserRound },
    { href: "#family-title", label: "People", icon: UsersRound },
    { href: "#contacts-title", label: "Trusted contacts", icon: PhoneCall },
    { href: "#medication-card-title", label: "Reminders & calls", icon: CalendarClock },
    { href: "#devices-title", label: "Devices", icon: Laptop },
    ...(state.role === "owner" ? [{ href: "#caregivers-title", label: "Caregivers", icon: UserRoundPlus }] : []),
    { href: "#recovery-title", label: "Recovery", icon: KeyRound },
  ] : [];
  const glance = state ? [
    { href: "#sharing-title", label: "Profile sharing", value: state.consent ? "On" : "Off" },
    { href: "#family-title", label: "People", value: String(state.family.length) },
    { href: "#contacts-title", label: "Trusted contacts", value: `${contacts.length} of ${contactLimit}` },
    { href: "#devices-title", label: "Paired devices", value: String(state.devices.length) },
    ...(state.role === "owner" ? [{ href: "#caregivers-title", label: "Caregivers", value: String(state.caregivers.length) }] : []),
  ] : [];

  return (
    <HouseholdFrame actions={state && <>
      <Button asChild className={actionClass} aria-label="Open companion">
        <Link href="/companion"><span className="hidden sm:inline">Open companion</span><span className="sm:hidden">Companion</span> <ArrowRight data-icon="inline-end" aria-hidden="true" className="max-sm:hidden" /></Link>
      </Button>
      <Button variant="outline" type="button" className={cn(outlineActionClass, "max-sm:size-11 max-sm:min-h-11 max-sm:px-0")} aria-label="Sign out" disabled={signingOut} onClick={() => void signOut()}>
        <LogOut aria-hidden="true" className="sm:hidden" /><span className="max-sm:sr-only">Sign out</span>
      </Button>
    </>}>
      <PageIntro
        eyebrow="Household settings"
        title={name ? <>{name}’s household</> : "Your household"}
        description="Manage the companion profile, family details, trusted contacts, reminders, and who has access."
      >
        {state && <div className="mt-5 flex flex-wrap items-center gap-2">
          <StatusPill tone="garden">{state.role === "owner" ? "You’re the owner" : "You’re a caregiver"}</StatusPill>
        </div>}
      </PageIntro>

      <p className="sr-only" role="status">{notice}</p>
      {problem && <div className="mb-6"><FormProblem message={problem} /></div>}
      {reading && <p role="status" className="flex items-center gap-3 text-lg text-muted-foreground">
        <LogoMark className="size-7" /> Opening your household…
      </p>}
      {!state && !reading && <Panel className="household-signed-out grid max-w-2xl justify-items-start gap-5 sm:p-10" aria-labelledby="household-unavailable">
        <LogoMark className="size-12" />
        <div>
          <h2 id="household-unavailable" className="font-heading text-[1.75rem] font-semibold leading-tight">{problem ? "Household unavailable" : "Sign in to your household"}</h2>
          <p className="mt-2 text-muted-foreground">{problem ? "We couldn’t open the household just now." : "Sign in to manage the companion profile, family details, reminders, and access."}</p>
        </div>
        <div className="flex flex-wrap gap-3">
          {problem ? <Button type="button" className={primaryActionClass} onClick={() => { setReading(true); void read(); }}>Try again</Button> : <>
            <Button asChild className={primaryActionClass}><Link href="/signin">Sign in</Link></Button>
            <Button asChild variant="outline" className={cn(outlineActionClass, "min-h-12")}><Link href="/signup">Create a household</Link></Button>
          </>}
        </div>
      </Panel>}

      {state && <div className="household-dashboard grid gap-10 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-12">
        <nav aria-label="Household sections" className="hidden lg:block">
          <div className="sticky top-28">
            <p className="eyebrow mb-3 px-3">On this page</p>
            <ul className="grid gap-0.5">
              {sections.map(({ href, label, icon: Icon }) => <li key={href}>
                <a href={href} className="flex min-h-11 items-center gap-3 rounded-xl px-3 py-2 font-semibold text-foreground/80 transition-colors hover:bg-card hover:text-foreground">
                  <Icon aria-hidden="true" strokeWidth={1.75} className="size-[1.125rem] shrink-0 text-primary" />{label}
                </a>
              </li>)}
            </ul>
          </div>
        </nav>

        <div className="grid min-w-0 gap-6 md:gap-8">
          <nav aria-label="Household at a glance">
            <ul className={cn("grid grid-cols-2 gap-3", glance.length === 5 ? "md:grid-cols-5" : "md:grid-cols-4")}>
              {glance.map(({ href, label, value }) => <li key={href} className={cn("min-w-0", glance.length % 2 === 1 && "last:col-span-2 md:last:col-span-1")}>
                <a href={href} className="flex h-full min-h-20 flex-col justify-between gap-1 rounded-2xl border border-border bg-card/70 px-4 py-3 transition-colors hover:border-input/50 hover:bg-card">
                  <span className="text-[0.9375rem] font-semibold text-muted-foreground">{label}</span>
                  <span className="font-heading text-[1.75rem] font-semibold leading-none">{value}</span>
                </a>
              </li>)}
            </ul>
          </nav>

          <div className="grid gap-6 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
            <Panel className="household-profile grid content-start gap-6" aria-labelledby="participant-title">
              <PanelHeader
                id="participant-title"
                icon={UserRound}
                title="Companion profile"
                description="Choose how Daylily addresses the person using the companion."
                actions={<HouseholdEditor
                  trigger={<Button variant="outline" className={outlineActionClass}>Edit profile</Button>}
                  title="Edit the companion profile"
                  description="Update the name, form of address, or time zone."
                  onSave={async (fields) => {
                    const name = fieldText(fields, "preferred_name");
                    const saved = await householdApi.saveProfile({
                      preferred_name: name,
                      timezone: fieldText(fields, "timezone"),
                      form_of_address: fieldText(fields, "form_of_address") || name,
                    });
                    update(() => saved, "Companion profile saved.");
                  }}
                ><ProfileFields profile={state.profile} assisted={state.profile.setup_mode === "assisted"} /></HouseholdEditor>}
              />
              <dl className="household-summary grid gap-3 sm:grid-cols-3">
                {[
                  ["Preferred name", state.profile.preferred_name],
                  ["Form of address", state.profile.form_of_address],
                  ["Time zone", timeZoneLabel(state.profile.timezone)],
                ].map(([term, detail]) => <div key={term} className="min-w-0 rounded-2xl bg-background/70 px-4 py-3.5">
                  <dt className="text-[0.9375rem] text-muted-foreground">{term}</dt>
                  <dd className="mt-0.5 font-heading text-xl font-semibold leading-snug [overflow-wrap:anywhere]">{detail}</dd>
                </div>)}
              </dl>
            </Panel>

            <Panel tone="garden" className="household-permissions grid content-start gap-5" aria-labelledby="sharing-title">
              <PanelHeader
                id="sharing-title"
                icon={ShieldCheck}
                title="Profile sharing"
                description={state.consent ? "The profile is available on paired devices and in local conversations." : "Paired devices use a generic profile."}
              />
              <div className="flex items-start gap-3.5 rounded-2xl border border-primary/15 bg-card/80 p-4">
                <SwitchGlyph on={state.consent} className="mt-0.5" />
                <div className="min-w-0">
                  <p className="font-bold leading-snug">{consentTitle}</p>
                  <p className="mt-1 text-[0.9375rem] font-bold text-primary">{state.consent ? "Sharing on" : "Sharing off"}</p>
                </div>
              </div>
              {state.role === "owner" ? <div>
                <HouseholdEditor
                  trigger={<Button variant="outline" className={outlineActionClass}>Change sharing</Button>}
                  title="Change profile sharing"
                  description="This setting applies to the companion profile and family details."
                  onSave={async (fields) => {
                    const saved = await householdApi.saveConsent(fields.has("consent"));
                    update(() => saved, "Sharing setting saved.");
                  }}
                ><ProfileConsent defaultChecked={state.consent} /></HouseholdEditor>
              </div> : <p className="household-subtext text-[0.9375rem] text-muted-foreground">The owner manages sharing. {consentDescription}</p>}
            </Panel>
          </div>

          <HouseholdPeople family={state.family} upsert={upsertMember} remove={(id, message) => update((current) => ({ ...current, family: current.family.filter((item) => item.id !== id) }), message)} />

          <HouseholdContacts contacts={contacts} preferredName={state.profile.preferred_name} sharing={state.consent} update={update} />

          <div className="grid gap-6 md:grid-cols-2">
            <EntryCard id="medication-card-title" icon={CalendarClock} title="Medication reminders"
              description="Set daily reminder times and check today’s delivery status."
              href="/household/medications" label="Manage medication reminders" />
            <EntryCard id="phone-card-title" icon={Phone} title="Phone settings"
              description="Review phone verification, reminder-call permission, and recent call status."
              href="/household/phone" label="Manage phone settings" />
          </div>

          <HouseholdAccess state={state} update={update} refresh={read} />
        </div>
      </div>}
    </HouseholdFrame>
  );
}
