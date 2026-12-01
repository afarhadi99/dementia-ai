"use client";

import { useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { Phone, PhoneOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Drawer, DrawerClose, DrawerContent, DrawerDescription, DrawerHeader, DrawerTitle, DrawerTrigger } from "@/components/ui/drawer";
import { formatPhone, type TrustedContact } from "@/lib/household-api";
import { cn } from "@/lib/utils";

/** June's fictional contact. The demo shows it but never dials it. */
export const demoContacts: TrustedContact[] = [
  { id: "sample-contact", name: "Maya", relationship: "Granddaughter", phone: "+12025550143" },
];

const wideQuery = "(min-width: 48rem)";

function subscribeToViewport(callback: () => void) {
  const media = window.matchMedia(wideQuery);
  media.addEventListener("change", callback);
  return () => media.removeEventListener("change", callback);
}

const trigger = "h-auto min-h-14 w-full gap-3 rounded-xl bg-card px-4 py-2 text-xl font-bold whitespace-normal [&_svg:not([class*='size-'])]:size-6";
const title = "font-heading text-3xl leading-tight font-semibold tracking-[-0.02em] text-foreground outline-none md:text-[2.125rem]";
const description = "text-lg leading-relaxed text-muted-foreground";
const contactLink = "h-auto min-h-20 w-full justify-start gap-4 rounded-2xl px-5 py-3 text-left whitespace-normal hover:bg-primary/90";
const iconCircle = "grid size-12 shrink-0 place-items-center rounded-full";
const close = "h-14 w-full rounded-xl bg-card text-lg font-bold";

function dialHref(phone: string) {
  return `tel:${phone.replace(/[^\d+]/g, "")}`;
}

/**
 * "Call someone": trusted contacts as large tel: links, so the device's own dialer places the call.
 * Daylily never knows whether a call connected, so the status text only says the phone is starting it.
 */
export function HelpPanel({ contacts, demo, open, onOpenChange }: {
  contacts: TrustedContact[];
  demo: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const wide = useSyncExternalStore(subscribeToViewport, () => window.matchMedia(wideQuery).matches, () => false);
  const [status, setStatus] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const returnTo = useRef<HTMLElement | null>(null);

  // Remember where focus was before the panel opened (the trigger, or the Talk button or composer when a
  // reply opened it), so closing puts the person back where they were.
  useLayoutEffect(() => {
    if (open) returnTo.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  }, [open]);

  function changeOpen(next: boolean) {
    if (!next) setStatus("");
    onOpenChange(next);
  }

  // Focus the title rather than the first contact, so a stray Enter or tap can't start a call.
  function focusHeading(event: Event) {
    event.preventDefault();
    heading.current?.focus();
  }

  function restoreFocus(event: Event) {
    const target = returnTo.current;
    returnTo.current = null;
    if (target && target !== document.body && target.isConnected) {
      event.preventDefault();
      target.focus();
    }
  }

  const people = demo ? demoContacts : contacts;
  const body = (
    <div className="grid gap-5">
      {people.length === 0
        ? <p className="rounded-2xl border bg-background px-5 py-4 text-xl leading-relaxed">
          No one has been added yet. Your family can add trusted contacts in Daylily.
        </p>
        : <ul className="grid gap-3">
          {people.map((person) => {
            const details = <span className="grid gap-0.5">
              <span className="text-2xl leading-tight font-bold">{demo ? person.name : `Call ${person.name}`}</span>
              <span className={cn("text-lg font-normal", demo ? "text-muted-foreground" : "text-primary-foreground/90")}>
                {person.relationship} · {formatPhone(person.phone)}
              </span>
            </span>;
            return <li key={person.id}>
              {demo
                ? <Button type="button" variant="outline" aria-disabled="true"
                  className="h-auto min-h-20 w-full cursor-not-allowed justify-start gap-4 rounded-2xl border-2 border-dashed bg-muted opacity-100 px-5 py-3 text-left whitespace-normal text-foreground hover:bg-muted">
                  <span className={cn(iconCircle, "bg-card text-muted-foreground")} aria-hidden="true">
                    <PhoneOff className="size-6" strokeWidth={1.75} />
                  </span>
                  <span className="grid gap-0.5">
                    {details}
                    <span className="text-lg font-bold text-foreground">Calling is turned off in the demo</span>
                  </span>
                </Button>
                : <Button asChild className={contactLink}>
                  <a href={dialHref(person.phone)}
                    onClick={() => setStatus(`Your phone is starting the call to ${person.name}. If nothing happens, ask someone nearby for help.`)}>
                    <span className={cn(iconCircle, "bg-primary-foreground/15")} aria-hidden="true">
                      <Phone className="size-6" strokeWidth={1.75} />
                    </span>
                    {details}
                  </a>
                </Button>}
            </li>;
          })}
        </ul>}

      {/* Always mounted so screen readers announce the text when it appears; while empty it sits out of the grid flow. */}
      <p role="status" aria-live="polite" className={cn("text-xl leading-relaxed font-bold empty:absolute", status && "rounded-2xl bg-garden-soft px-5 py-4 text-primary")}>
        {status}
      </p>

      {demo
        ? <p className="text-lg text-muted-foreground">In a real emergency, call 911.</p>
        : <a href="tel:911"
          className="inline-flex min-h-12 w-fit items-center rounded-md text-lg font-bold text-primary underline decoration-primary/40 underline-offset-4 hover:decoration-primary"
          onClick={() => setStatus("Your phone is starting the call to 911. If nothing happens, ask someone nearby for help.")}>
          If you’re hurt or in danger, call 911.
        </a>}
    </div>
  );

  const descriptionText = demo
    ? "This is June’s fictional profile, so calling is turned off."
    : people.length ? "Tap a name and your phone will start the call." : "Daylily can’t start a call yet.";

  const triggerButton = (
    <Button variant="outline" className={trigger}>
      <Phone data-icon="inline-start" className="text-primary" strokeWidth={1.75} aria-hidden="true" /> Call someone
    </Button>
  );

  if (wide) return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogTrigger asChild>{triggerButton}</DialogTrigger>
      <DialogContent className="max-h-[90dvh] gap-6 overflow-y-auto overscroll-contain rounded-3xl bg-card p-6 text-base sm:max-w-lg md:p-8"
        showCloseButton={false} onOpenAutoFocus={focusHeading} onCloseAutoFocus={restoreFocus}>
        <DialogHeader className="gap-2">
          <DialogTitle ref={heading} tabIndex={-1} className={title}>Who would you like to call?</DialogTitle>
          <DialogDescription className={description}>{descriptionText}</DialogDescription>
        </DialogHeader>
        {body}
        <DialogClose asChild><Button variant="outline" className={close}>Close</Button></DialogClose>
      </DialogContent>
    </Dialog>
  );

  return (
    <Drawer open={open} onOpenChange={changeOpen} autoFocus>
      <DrawerTrigger asChild>{triggerButton}</DrawerTrigger>
      <DrawerContent className="overscroll-contain border-border bg-card pb-[env(safe-area-inset-bottom)] text-base data-[vaul-drawer-direction=bottom]:max-h-[90dvh] data-[vaul-drawer-direction=bottom]:rounded-t-3xl"
        onOpenAutoFocus={focusHeading} onCloseAutoFocus={restoreFocus}>
        <DrawerHeader className="items-start gap-2 px-5 pt-4 pb-3 text-left group-data-[vaul-drawer-direction=bottom]/drawer-content:text-left">
          <DrawerTitle ref={heading} tabIndex={-1} className={title}>Who would you like to call?</DrawerTitle>
          <DrawerDescription className={description}>{descriptionText}</DrawerDescription>
        </DrawerHeader>
        <div className="grid gap-5 overflow-y-auto px-5 pb-5" data-vaul-no-drag>
          {body}
          <DrawerClose asChild><Button variant="outline" className={close}>Close</Button></DrawerClose>
        </div>
      </DrawerContent>
    </Drawer>
  );
}
