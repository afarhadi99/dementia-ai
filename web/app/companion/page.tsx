"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ConversationHome } from "@/components/conversation-home";
import { Button } from "@/components/ui/button";
import { getHousehold, type HouseholdState } from "@/lib/household-api";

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
  return <main className="page-width private-entry">
    <h1>Your companion</h1>
    {access.status === "loading" && <p role="status">Opening your household…</p>}
    {access.status === "signed-out" && <>
      <p>Sign in or enter a pairing code from your household.</p>
      <nav className="household-nav"><Link className="household-link" href="/setup?view=login">Sign in</Link>
        <Link className="household-link" href="/setup?view=pair">Pair this device</Link></nav>
    </>}
    {access.status === "unavailable" && <>
      <p role="alert">Daylily couldn’t open your household. Please try again.</p>
      <Button onClick={refresh}>Try again</Button>
    </>}
    {access.status === "loaded" && <>
      <p>Your household has paused profile sharing. You can still talk with the sample companion.</p>
      {access.state.role !== "device" && <Link className="household-link" href="/household">Household settings</Link>}
    </>}
    <p><Link className="household-link" href="/">Open the sample companion</Link></p>
  </main>;
}
