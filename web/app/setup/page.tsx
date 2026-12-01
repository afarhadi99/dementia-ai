import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { AuthHeading, AuthShell, type AuthPanel } from "@/components/auth/auth-shell";
import { setupViews, type SetupView } from "@/components/auth/setup-views";
import { SetupScreen } from "@/components/household-setup";
import { Button } from "@/components/ui/button";

type Props = { searchParams: Promise<{ view?: string | string[] }> };

const screens: Record<SetupView, { title: string; eyebrow: string; description: string; panel: AuthPanel }> = {
  pair: {
    title: "Pair this device",
    eyebrow: "Companion device",
    description: "On the device you’ll use for conversations, enter the one-time code from your household settings.",
    panel: {
      label: "Setting up the companion",
      title: "One code, and this device is ready to talk.",
      steps: [
        "Someone in the household creates a pairing code in Household settings.",
        "Enter it here, on the phone or tablet the person will use.",
        "Daylily opens the companion, with the profile the household chose to share.",
      ],
    },
  },
  invite: {
    title: "Join as a caregiver",
    eyebrow: "Caregiver invitation",
    description: "Enter the code the household owner gave you, then create your sign-in.",
    panel: {
      label: "Helping together",
      title: "Caring is easier when it’s shared.",
      steps: [
        "The household owner creates an invitation code for you.",
        "Enter it here with your own email and password.",
        "The owner can see who has access and remove it at any time.",
      ],
    },
  },
  recovery: {
    title: "Recover access",
    eyebrow: "Reset your password",
    description: "Use the recovery code you saved from Household settings to choose a new password.",
    panel: {
      label: "Recovering access",
      title: "A saved code lets you choose a new password.",
      steps: [
        "Enter the recovery code you saved from Household settings.",
        "Add the email you’ll sign in with and a new password.",
        "Only your most recent code works, and only once. The account is signed out everywhere else.",
      ],
    },
  },
};

function chosenView(view: string | string[] | undefined) {
  if (view === "login") redirect("/signin");
  const known = setupViews.find((name) => name === view);
  // No view, "register" or anything unknown: creating a household now lives at /signup.
  if (!known) redirect("/signup");
  return known;
}

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const { view } = await searchParams;
  const known = setupViews.find((name) => name === view);
  return { title: known ? screens[known].title : "Create your household", referrer: "same-origin" };
}

export default async function SetupPage({ searchParams }: Props) {
  const view = chosenView((await searchParams).view);
  const screen = screens[view];
  return (
    <AuthShell
      panel={screen.panel}
      headerAction={<Button asChild variant="ghost" className="h-11 px-4 text-base font-bold"><Link href="/signin">Sign in</Link></Button>}>
      <AuthHeading eyebrow={screen.eyebrow} title={screen.title}>{screen.description}</AuthHeading>
      <SetupScreen key={view} view={view} />
    </AuthShell>
  );
}
