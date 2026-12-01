"use client";

import { ArrowRight, HeartHandshake, Laptop, MessagesSquare, UserRound } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { FieldGroup, FieldLegend, FieldSet } from "@/components/ui/field";
import { fieldText, FormProblem, HouseholdFrame, ProfileConsent, ProfileFields, TextField } from "@/components/household-shared";
import { householdApi, householdErrorMessage, type HouseholdState, type SetupMode } from "@/lib/household-api";

export type SetupView = "register" | "login" | "pair" | "invite" | "recovery";

const screen = {
  register: { title: "Make Daylily yours", description: "Start with a name and a time zone. You can add family details or invite help later.", action: "Create household" },
  login: { title: "Sign in", description: "Open your household to update its profile, family details, or devices.", action: "Sign in" },
  pair: { title: "Pair this device", description: "On the device you’ll use for conversations, enter the one-time code from your household settings.", action: "Pair and open companion" },
  invite: { title: "Join as a caregiver", description: "Enter the code the household owner gave you, then create your sign-in.", action: "Join household" },
  recovery: { title: "Recover access", description: "Use the recovery code you saved from Household settings to choose a new password.", action: "Reset password" },
};

export function SetupScreen({ view }: { view: SetupView }) {
  const [setupMode, setSetupMode] = useState<SetupMode>("self");
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState("");
  const content = screen[view];
  const needsCode = view === "pair" || view === "invite" || view === "recovery";
  const createsPassword = view !== "login";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const fields = new FormData(event.currentTarget);
    const account = { email: fieldText(fields, "email"), password: String(fields.get("password") ?? "") };
    const code = fieldText(fields, "code");
    setProblem("");
    setPending(true);

    try {
      let state: HouseholdState;
      switch (view) {
        case "register": {
          const name = fieldText(fields, "preferred_name");
          state = await householdApi.register({
            ...account,
            setup_mode: setupMode,
            preferred_name: name,
            timezone: fieldText(fields, "timezone"),
            form_of_address: fieldText(fields, "form_of_address") || name,
            consent: fields.has("consent"),
          });
          break;
        }
        case "login": state = await householdApi.login(account); break;
        case "pair": state = await householdApi.redeemDevice(code); break;
        case "invite": state = await householdApi.redeemInvite({ ...account, code }); break;
        case "recovery": state = await householdApi.resetPassword({ ...account, code }); break;
      }
      window.location.replace(state.role === "device" ? "/companion" : "/household");
    } catch (error) {
      setProblem(householdErrorMessage(error));
      setPending(false);
    }
  }

  return (
    <HouseholdFrame actions={view !== "login" && <Button asChild variant="outline"><Link href="/setup?view=login">Sign in</Link></Button>}>
      <div className={view === "register" ? "setup-layout" : "setup-layout setup-compact"}>
        <div className="setup-primary">
          <header className="household-intro">
            <h1>{content.title}</h1>
            <p>{content.description}</p>
          </header>

          <form className="household-card setup-form" onSubmit={submit} aria-busy={pending}>
            {view === "register" && <>
              <FieldSet className="setup-choice">
                <FieldLegend>Who is this for?</FieldLegend>
                <div className="setup-options">
                  <label>
                    <input type="radio" name="setup_mode" value="self" checked={setupMode === "self"} onChange={() => setSetupMode("self")} />
                    <UserRound aria-hidden="true" /> For me
                  </label>
                  <label>
                    <input type="radio" name="setup_mode" value="assisted" checked={setupMode === "assisted"} onChange={() => setSetupMode("assisted")} />
                    <HeartHandshake aria-hidden="true" /> I’m helping someone
                  </label>
                </div>
              </FieldSet>
              <FieldSet className="household-fieldset">
                <FieldLegend>{setupMode === "self" ? "Your profile" : "Their profile"}</FieldLegend>
                <ProfileFields assisted={setupMode === "assisted"} />
              </FieldSet>
            </>}

            <FieldSet className="household-fieldset">
              {view === "register" && <FieldLegend>Your sign-in</FieldLegend>}
              <FieldGroup className="household-fields">
                {needsCode && <TextField
                  label={view === "pair" ? "Pairing code" : view === "invite" ? "Invitation code" : "Recovery code"}
                  name="code"
                  maxLength={view === "recovery" ? 45 : 24}
                  autoComplete="off"
                  autoCapitalize="characters"
                  spellCheck={false}
                  required
                />}
                {view !== "pair" && <>
                  <TextField label="Email" name="email" type="email" autoComplete="username" maxLength={254} required />
                  <TextField
                    label={view === "recovery" ? "New password" : "Password"}
                    name="password"
                    type="password"
                    description={createsPassword ? "Use at least 12 characters." : undefined}
                    autoComplete={createsPassword ? "new-password" : "current-password"}
                    minLength={createsPassword ? 12 : undefined}
                    maxLength={128}
                    required
                  />
                </>}
              </FieldGroup>
            </FieldSet>

            {view === "register" && <ProfileConsent />}
            {problem && <FormProblem message={problem} />}
            <Button className="household-primary" disabled={pending} type="submit">
              {pending ? "Working…" : content.action} <ArrowRight data-icon="inline-end" aria-hidden="true" />
            </Button>
          </form>

          <nav className="setup-links" aria-label="Other ways to access Daylily">
            {view !== "register" && <Link href="/setup">Create a household</Link>}
            {view === "login" && <Link href="/setup?view=recovery">Recover access</Link>}
            {view !== "invite" && <Link href="/setup?view=invite">Use a caregiver invitation</Link>}
            {view !== "pair" && <Link href="/setup?view=pair">Pair this device</Link>}
          </nav>
        </div>

        {view === "register" && <aside className="setup-aside" aria-labelledby="setup-aside-title">
          <MessagesSquare aria-hidden="true" />
          <h2 id="setup-aside-title">Try a conversation</h2>
          <p>Hear a sample using June’s fictional profile. You can come back and finish setting up afterward.</p>
          <Button asChild variant="outline"><Link href="/">Open the sample companion <ArrowRight data-icon="inline-end" aria-hidden="true" /></Link></Button>
          <div className="setup-aside-note"><Laptop aria-hidden="true" /><p>Already have a code for this device? <Link href="/setup?view=pair">Pair it here</Link>.</p></div>
        </aside>}
      </div>
    </HouseholdFrame>
  );
}
