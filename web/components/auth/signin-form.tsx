"use client";

import type { FormEvent } from "react";
import { householdApi } from "@/lib/household-api";
import { AuthField, fieldText, FormAlert, PasswordField, SubmitButton, useAccessSubmit } from "./auth-fields";
import { AuthLink, OtherWays } from "./other-ways";

export function SigninForm() {
  const { pending, problem, run } = useAccessSubmit();

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    void run(() => householdApi.login({ email: fieldText(fields, "email"), password: String(fields.get("password") ?? "") }));
  }

  return (
    <div>
      <form onSubmit={signIn} aria-busy={pending} aria-label="Sign in" className="grid gap-6">
        <FormAlert problem={problem} />
        <AuthField label="Email" name="email" type="email" autoComplete="username" inputMode="email" maxLength={254} required />
        <div className="grid gap-2">
          <PasswordField label="Password" name="password" autoComplete="current-password" maxLength={128} required />
          <p className="text-base text-muted-foreground">
            Forgot your password? <AuthLink href="/setup?view=recovery">Use a recovery code</AuthLink>
          </p>
        </div>
        <SubmitButton pending={pending}>Sign in</SubmitButton>
      </form>

      <OtherWays links={[
        { href: "/setup?view=pair", label: "Pair a companion device instead", hint: "For the phone or tablet the person talks with." },
        { href: "/setup?view=invite", label: "Join with a caregiver invitation", hint: "If a household owner gave you a code." },
      ]}>
        <p>New here? <AuthLink href="/signup">Create a household</AuthLink></p>
      </OtherWays>
    </div>
  );
}
