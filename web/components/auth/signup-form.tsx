"use client";

import { ArrowLeft, ArrowRight, HeartHandshake, UserRound } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { consentDescription, consentTitle } from "@/components/household-shared";
import { Button } from "@/components/ui/button";
import { householdApi, type SetupMode } from "@/lib/household-api";
import { cn } from "@/lib/utils";
import { AuthField, CheckRow, fieldText, FormAlert, PasswordField, SubmitButton, TimeZoneSelect, useAccessSubmit } from "./auth-fields";

type Profile = { preferred_name: string; timezone: string; form_of_address: string };

const modes = [
  { value: "self", title: "For me", description: "I’ll be talking with Daylily myself.", Icon: UserRound },
  { value: "assisted", title: "I’m helping someone", description: "I’m setting it up for a parent, partner or friend.", Icon: HeartHandshake },
] as const;

/**
 * Two calm steps in two separate forms, so each step validates only its own fields.
 * Step 1 stays mounted (hidden) while step 2 shows, so going back keeps what was typed.
 */
export function SignupForm() {
  const [step, setStep] = useState<1 | 2>(1);
  const [setupMode, setSetupMode] = useState<SetupMode>("self");
  const [profile, setProfile] = useState<Profile | null>(null);
  const { pending, problem, run } = useAccessSubmit();
  const stepOneHeading = useRef<HTMLHeadingElement>(null);
  const stepTwoHeading = useRef<HTMLHeadingElement>(null);
  const assisted = setupMode === "assisted";

  const moved = useRef(false);

  // After the user changes step, move focus to the new step's heading so screen readers announce it.
  useEffect(() => {
    if (!moved.current) return;
    (step === 1 ? stepOneHeading : stepTwoHeading).current?.focus();
  }, [step]);

  function goTo(next: 1 | 2) {
    moved.current = true;
    setStep(next);
  }

  function continueToAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setProfile({
      preferred_name: fieldText(fields, "preferred_name"),
      timezone: fieldText(fields, "timezone"),
      form_of_address: fieldText(fields, "form_of_address"),
    });
    goTo(2);
  }

  function createHousehold(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!profile) return goTo(1);
    const fields = new FormData(event.currentTarget);
    void run(() => householdApi.register({
      email: fieldText(fields, "email"),
      password: String(fields.get("password") ?? ""),
      setup_mode: setupMode,
      preferred_name: profile.preferred_name,
      timezone: profile.timezone,
      form_of_address: profile.form_of_address || profile.preferred_name,
      consent: fields.has("consent"),
    }));
  }

  return (
    <div>
      <StepMeter step={step} />

      <form hidden={step !== 1} onSubmit={continueToAccount} aria-labelledby="signup-step-1" className="grid gap-7">
        <h2 id="signup-step-1" ref={stepOneHeading} tabIndex={-1} className="font-display-soft text-[1.75rem] leading-tight font-medium outline-none">
          Who is Daylily for?
        </h2>

        <fieldset className="grid gap-3">
          <legend className="sr-only">Who is Daylily for?</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            {modes.map(({ value, title, description, Icon }) => (
              <label key={value}
                className={cn(
                  "relative grid cursor-pointer gap-2 rounded-2xl border border-border bg-card p-4 pr-12 transition-colors hover:border-foreground/40",
                  "has-[:checked]:border-primary has-[:checked]:bg-garden-soft/70 has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-offset-3 has-[:focus-visible]:outline-ring",
                )}>
                <input type="radio" name="setup_mode" value={value} checked={setupMode === value}
                  aria-labelledby={`setup-mode-${value}`} aria-describedby={`setup-mode-${value}-hint`}
                  onChange={() => setSetupMode(value)} className="absolute top-4 right-4 size-5 cursor-pointer accent-primary focus-visible:outline-none" />
                <Icon className="size-6 text-primary" strokeWidth={1.75} aria-hidden="true" />
                <span id={`setup-mode-${value}`} className="text-[1.0625rem] font-bold">{title}</span>
                <span id={`setup-mode-${value}-hint`} className="text-base leading-snug text-muted-foreground">{description}</span>
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset className="grid gap-5">
          <legend className="mb-4 text-lg font-bold">{assisted ? "Their profile" : "Your profile"}</legend>
          <AuthField label="Preferred name" name="preferred_name" maxLength={80} required autoComplete={assisted ? "off" : "given-name"}
            description={assisted ? "The name they like to go by." : "The name you like to go by."} />
          <TimeZoneSelect description={assisted ? "Where they live, so the time of day is right." : "Where you live, so the time of day is right."} />
          <AuthField label={assisted ? "How should Daylily address them? (optional)" : "How should Daylily address you? (optional)"}
            name="form_of_address" maxLength={80} autoComplete="off"
            description="For example “Mom” or “Mr. Rivera”. Leave blank to use the preferred name." />
        </fieldset>

        <Button type="submit" className="h-12 w-full gap-2 rounded-xl text-[1.0625rem] font-bold">
          Continue <ArrowRight className="size-5" strokeWidth={1.75} aria-hidden="true" />
        </Button>
      </form>

      <form hidden={step !== 2} onSubmit={createHousehold} aria-labelledby="signup-step-2" aria-busy={pending} className="grid gap-7">
        <div className="grid gap-2">
          <h2 id="signup-step-2" ref={stepTwoHeading} tabIndex={-1} className="font-display-soft text-[1.75rem] leading-tight font-medium outline-none">
            Your sign-in details
          </h2>
          <p className="text-muted-foreground">
            {assisted && profile ? `You’ll use these to manage ${profile.preferred_name}’s household.` : "You’ll use these to manage the household."}
          </p>
        </div>

        <FormAlert problem={problem} />

        <div className="grid gap-5">
          <AuthField label="Email" name="email" type="email" autoComplete="username" inputMode="email" maxLength={254} required />
          <PasswordField label="Password" name="password" autoComplete="new-password" minLength={12} maxLength={128} required
            description="Use at least 12 characters. A short phrase is easy to remember." />
        </div>

        <CheckRow name="consent" title={consentTitle} description={consentDescription} />

        <div className="grid gap-3">
          <SubmitButton pending={pending}>Create household</SubmitButton>
          <Button type="button" variant="ghost" onClick={() => goTo(1)} disabled={pending}
            className="h-12 w-full gap-2 rounded-xl text-[1.0625rem] font-bold text-primary">
            <ArrowLeft className="size-5" strokeWidth={1.75} aria-hidden="true" /> Back to the profile
          </Button>
        </div>
      </form>

      <p className="mt-10 border-t border-border pt-6 text-[1.0625rem]">
        Already have a household?{" "}
        <Link href="/signin" className="font-bold text-primary underline underline-offset-4 hover:no-underline">Sign in</Link>
      </p>
    </div>
  );
}

function StepMeter({ step }: { step: 1 | 2 }) {
  return (
    <div className="mb-6 flex items-center gap-4">
      <p className="text-base font-bold whitespace-nowrap text-muted-foreground">Step {step} of 2</p>
      <div aria-hidden="true" className="flex flex-1 gap-1.5">
        {[1, 2].map((segment) => (
          <span key={segment} className={cn("h-1.5 flex-1 rounded-full transition-colors", segment <= step ? "bg-primary" : "bg-border")} />
        ))}
      </div>
    </div>
  );
}
