"use client";

import { ArrowRight, CalendarClock, Flower2, Phone, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { HouseholdAccess } from "@/components/household-access";
import { HouseholdPeople } from "@/components/household-people";
import { consentDescription, fieldText, FormProblem, HouseholdEditor, HouseholdFrame, ProfileConsent, ProfileFields } from "@/components/household-shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { getHousehold, householdApi, householdErrorMessage, type FamilyMember, type HouseholdState } from "@/lib/household-api";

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
      window.location.replace("/setup?view=login");
    } catch (error) {
      setProblem(householdErrorMessage(error));
      setSigningOut(false);
    }
  }

  return (
    <HouseholdFrame actions={state && <>
      <Button asChild><Link href="/companion">Open companion <ArrowRight data-icon="inline-end" aria-hidden="true" /></Link></Button>
      <Button variant="outline" type="button" disabled={signingOut} onClick={() => void signOut()}>Sign out</Button>
    </>}>
      <header className="household-intro">
        <h1>Your household</h1>
        <p>Manage the companion profile, family details, reminders, and who has access.</p>
      </header>

      <p className="sr-only" role="status">{notice}</p>
      {problem && <FormProblem message={problem} />}
      {reading && <p role="status">Opening your household…</p>}
      {!state && !reading && <section className="household-card household-signed-out" aria-labelledby="household-unavailable">
        <h2 id="household-unavailable">{problem ? "Household unavailable" : "Sign in to your household"}</h2>
        <div className="household-actions">
          {problem ? <Button type="button" onClick={() => { setReading(true); void read(); }}>Try again</Button> : <>
            <Button asChild><Link href="/setup?view=login">Sign in</Link></Button>
            <Button asChild variant="outline"><Link href="/setup">Create a household</Link></Button>
          </>}
        </div>
      </section>}

      {state && <div className="household-dashboard">
        <section className="household-card household-section household-profile" aria-labelledby="participant-title">
          <div className="household-section-head">
            <div><h2 id="participant-title"><Flower2 aria-hidden="true" /> Companion profile</h2><p>Choose how Daylily addresses the person using the companion.</p></div>
            <HouseholdEditor
              trigger={<Button variant="outline">Edit profile</Button>}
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
            ><ProfileFields profile={state.profile} assisted={state.profile.setup_mode === "assisted"} /></HouseholdEditor>
          </div>
          <dl className="household-summary">
            <div><dt>Preferred name</dt><dd>{state.profile.preferred_name}</dd></div>
            <div><dt>Time zone</dt><dd>{state.profile.timezone.replaceAll("_", " ")}</dd></div>
            <div><dt>Form of address</dt><dd>{state.profile.form_of_address}</dd></div>
          </dl>
        </section>

        <section className="household-card household-section household-permissions" aria-labelledby="sharing-title">
          <div className="household-section-head">
            <div><h2 id="sharing-title"><ShieldCheck aria-hidden="true" /> Profile sharing</h2><p>{state.consent ? "The profile is available on paired devices and in local conversations." : "Paired devices use a generic profile."}</p></div>
            <Badge variant="secondary">{state.consent ? "Sharing on" : "Sharing off"}</Badge>
          </div>
          {state.role === "owner" ? <div className="household-actions">
            <HouseholdEditor
              trigger={<Button variant="outline">Change sharing</Button>}
              title="Change profile sharing"
              description="This setting applies to the companion profile and family details."
              onSave={async (fields) => {
                const saved = await householdApi.saveConsent(fields.has("consent"));
                update(() => saved, "Sharing setting saved.");
              }}
            ><ProfileConsent defaultChecked={state.consent} /></HouseholdEditor>
          </div> : <p className="household-subtext">The owner manages sharing. {consentDescription}</p>}
        </section>

        <section className="household-card household-section" aria-labelledby="medication-card-title">
          <div className="household-section-head">
            <div><h2 id="medication-card-title"><CalendarClock aria-hidden="true" /> Medication reminders</h2><p>Set daily reminder times and check today’s delivery status.</p></div>
          </div>
          <div className="household-actions"><Button asChild variant="outline"><Link href="/household/medications">Manage medication reminders <ArrowRight data-icon="inline-end" aria-hidden="true" /></Link></Button></div>
        </section>

        <section className="household-card household-section" aria-labelledby="phone-card-title">
          <div className="household-section-head">
            <div><h2 id="phone-card-title"><Phone aria-hidden="true" /> Phone settings</h2><p>Review phone verification, reminder-call permission, and recent call status.</p></div>
          </div>
          <div className="household-actions"><Button asChild variant="outline"><Link href="/household/phone">Manage phone settings <ArrowRight data-icon="inline-end" aria-hidden="true" /></Link></Button></div>
        </section>

        <HouseholdPeople family={state.family} upsert={upsertMember} remove={(id, message) => update((current) => ({ ...current, family: current.family.filter((item) => item.id !== id) }), message)} />
        <HouseholdAccess state={state} update={update} refresh={read} />
      </div>}
    </HouseholdFrame>
  );
}
