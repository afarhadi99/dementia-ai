import type { Metadata } from "next";
import Link from "next/link";
import { AuthHeading, AuthShell } from "@/components/auth/auth-shell";
import { SignupForm } from "@/components/auth/signup-form";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = {
  title: "Create your household",
  description: "Set up Daylily for yourself or for someone you care for.",
  referrer: "same-origin",
};

export default function SignupPage() {
  return (
    <AuthShell
      headerAction={<Button asChild variant="ghost" className="h-11 px-4 text-base font-bold"><Link href="/signin">Sign in</Link></Button>}
      panel={{
        label: "What happens next",
        title: "A few quiet steps, at your own pace.",
        steps: [
          "Add family names and approved photos, so Daylily can talk about the people who matter.",
          "Pair the phone or tablet that will be used for conversations.",
          "Invite a caregiver to help. You stay in control of what Daylily knows.",
        ],
        photo: true,
      }}>
      <AuthHeading eyebrow="Create a household" title={<>Make Daylily <em className="font-display-soft">yours</em>.</>}>
        Start with a name and a time zone. You can add family details or invite help later.
      </AuthHeading>
      <SignupForm />
    </AuthShell>
  );
}
