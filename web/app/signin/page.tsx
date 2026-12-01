import type { Metadata } from "next";
import Link from "next/link";
import { AuthHeading, AuthShell } from "@/components/auth/auth-shell";
import { SigninForm } from "@/components/auth/signin-form";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = {
  title: "Sign in",
  description: "Open your Daylily household to update its profile, family details or devices.",
  referrer: "same-origin",
};

export default function SigninPage() {
  return (
    <AuthShell
      headerAction={<Button asChild variant="ghost" className="h-11 px-4 text-base font-bold"><Link href="/signup">Create a household</Link></Button>}
      panel={{
        label: "Welcome back",
        title: "Everything the household chose to share, in one place.",
        body: "Update family names and photos, look after paired devices, and choose which reminders Daylily may read aloud.",
        photo: true,
      }}>
      <AuthHeading eyebrow="Welcome back" title="Sign in">
        Open your household to update its profile, family details or devices.
      </AuthHeading>
      <SigninForm />
    </AuthShell>
  );
}
