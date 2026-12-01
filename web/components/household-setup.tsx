"use client";

import type { FormEvent } from "react";
import { AuthField, fieldText, FormAlert, PasswordField, SubmitButton, useAccessSubmit } from "@/components/auth/auth-fields";
import { AuthLink, OtherWays } from "@/components/auth/other-ways";
import { setupViews, type SetupView } from "@/components/auth/setup-views";
import { householdApi } from "@/lib/household-api";

export type { SetupView };

const codeField = {
  pair: { label: "Pairing code", maxLength: 24, hint: "The one-time code from Household settings, on the device you’ll use for conversations." },
  invite: { label: "Invitation code", maxLength: 24, hint: "The code the household owner gave you." },
  recovery: { label: "Recovery code", maxLength: 45, hint: "The recovery code you saved from Household settings." },
} satisfies Record<SetupView, { label: string; maxLength: number; hint: string }>;

const action = { pair: "Pair and open companion", invite: "Join household", recovery: "Reset password" } satisfies Record<SetupView, string>;

const elsewhere = {
  pair: { href: "/setup?view=pair", label: "Pair a companion device", hint: "For the phone or tablet the person talks with." },
  invite: { href: "/setup?view=invite", label: "Join with a caregiver invitation", hint: "If a household owner gave you a code." },
  recovery: { href: "/setup?view=recovery", label: "Reset a password", hint: "With a recovery code you saved earlier." },
};

export function SetupScreen({ view }: { view: SetupView }) {
  const { pending, problem, run } = useAccessSubmit();
  const code = codeField[view];

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const account = { email: fieldText(fields, "email"), password: String(fields.get("password") ?? "") };
    const value = fieldText(fields, "code");
    void run(() => {
      switch (view) {
        case "pair": return householdApi.redeemDevice(value);
        case "invite": return householdApi.redeemInvite({ ...account, code: value });
        case "recovery": return householdApi.resetPassword({ ...account, code: value });
      }
    });
  }

  return (
    <div>
      <form onSubmit={submit} aria-busy={pending} aria-label={action[view]} className="grid gap-6">
        <FormAlert problem={problem} />
        <AuthField label={code.label} name="code" description={code.hint} maxLength={code.maxLength}
          autoComplete="off" autoCapitalize="characters" autoCorrect="off" spellCheck={false} required
          className="font-mono tracking-[0.08em]" />
        {view !== "pair" && <>
          <AuthField label="Email" name="email" type="email" autoComplete="username" inputMode="email" maxLength={254} required />
          <PasswordField label={view === "recovery" ? "New password" : "Password"} name="password" autoComplete="new-password"
            minLength={12} maxLength={128} required description="Use at least 12 characters." />
        </>}
        <SubmitButton pending={pending}>{action[view]}</SubmitButton>
      </form>

      <OtherWays links={setupViews.filter((other) => other !== view).map((other) => elsewhere[other])}>
        <p>Have a password? <AuthLink href="/signin">Sign in</AuthLink></p>
        <p>New here? <AuthLink href="/signup">Create a household</AuthLink></p>
      </OtherWays>
    </div>
  );
}
