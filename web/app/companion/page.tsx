"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ConversationHome } from "@/components/conversation-home";
import { Logo } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";
import { getHousehold, type HouseholdState } from "@/lib/household-api";
import { cn } from "@/lib/utils";

const action = "h-12 rounded-xl text-lg font-bold";

type Access = { status: "loading" | "signed-out" | "unavailable" } | { status: "loaded"; state: HouseholdState };

export default function CompanionPage() {
  const [access, setAccess] = useState<Access>({ status: "loading" });
  const request = useRef<AbortController | null>(null);
  const refresh = useCallback(() => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    void getHousehold(controller.signal).then(
      (state) => {
        if (!controller.signal.aborted) setAccess(state ? { status: "loaded", state } : { status: "signed-out" });
      },
      () => {
        if (!controller.signal.aborted) setAccess({ status: "unavailable" });
      },
    );
  }, []);

  useEffect(() => {
    function checkVisible() {
      if (document.visibilityState === "visible") void refresh();
    }
    function hide() {
      request.current?.abort();
      setAccess({ status: "loading" });
    }
    void refresh();
    const timer = window.setInterval(checkVisible, 15_000);
    window.addEventListener("focus", checkVisible);
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", checkVisible);
    document.addEventListener("visibilitychange", checkVisible);
    return () => {
      request.current?.abort();
      window.clearInterval(timer);
      window.removeEventListener("focus", checkVisible);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", checkVisible);
      document.removeEventListener("visibilitychange", checkVisible);
    };
  }, [refresh]);

  if (access.status === "loaded" && access.state.consent) {
    const { household_id, role, profile, family, memory } = access.state;
    return <ConversationHome key={JSON.stringify([household_id, role, profile, family, memory?.revision])} household={access.state} onAccessChanged={refresh} />;
  }
  return <main className="paper-grain flex min-h-dvh items-center justify-center bg-background px-4 py-12">
    <div className="w-full max-w-lg rounded-3xl border bg-card px-6 py-10 text-center shadow-[0_1px_2px_rgb(23_35_28/0.05),0_1.5rem_3rem_-2rem_rgb(23_35_28/0.35)] sm:px-10">
      <Link href="/" className="inline-flex rounded-md" aria-label="Daylily home"><Logo /></Link>
      <h1 className="mt-8 font-display-soft text-[2.5rem] leading-[1.05] font-medium md:text-5xl">Your companion</h1>
      <div className="mt-4 grid gap-5 text-lg text-muted-foreground">
        {access.status === "loading" && <p role="status">Opening your household…</p>}
        {access.status === "signed-out" && <>
          <p>Sign in or enter a pairing code from your household.</p>
          <nav aria-label="Household access" className="grid gap-3 sm:grid-cols-2">
            <Button asChild className={action}><Link href="/signin">Sign in</Link></Button>
            <Button asChild variant="outline" className={cn(action, "bg-card text-foreground")}><Link href="/setup?view=pair">Pair this device</Link></Button>
          </nav>
        </>}
        {access.status === "unavailable" && <>
          <p role="alert" className="text-foreground">Daylily couldn’t open your household. Please try again.</p>
          <Button className={cn(action, "mx-auto w-full sm:w-auto sm:px-8")} onClick={refresh}>Try again</Button>
        </>}
        {access.status === "loaded" && <>
          <p>Your household has paused profile sharing. You can still talk with the sample companion.</p>
          {access.state.role !== "device" && <Button asChild variant="outline" className={cn(action, "mx-auto w-full bg-card text-foreground sm:w-auto sm:px-8")}><Link href="/household">Household settings</Link></Button>}
        </>}
      </div>
      <p className="mt-8 border-t pt-6">
        <Link className="inline-flex min-h-12 items-center rounded-md px-1 text-lg font-bold text-primary underline decoration-primary/40 underline-offset-4 hover:decoration-primary" href="/demo">Open the sample companion</Link>
      </p>
    </div>
  </main>;
}
