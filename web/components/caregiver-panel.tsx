"use client";

import { HeartHandshake, Sprout, UserRound } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Drawer, DrawerClose, DrawerContent, DrawerDescription, DrawerHeader, DrawerTitle, DrawerTrigger } from "@/components/ui/drawer";
import { Separator } from "@/components/ui/separator";
import type { Session } from "@/lib/gateway";

const trigger = "h-12 gap-2 rounded-full bg-card px-4 text-base font-bold [&_svg:not([class*='size-'])]:size-5";
const title = "font-heading text-3xl leading-tight font-semibold text-foreground";
const description = "text-base text-muted-foreground";
const done = "h-12 w-full rounded-xl text-lg font-bold hover:bg-primary/90";
const row = "grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-3";

export function CaregiverPanel({ session }: { session: Session | null }) {
  const mode = session?.mode === "modal" ? "Modal voice" : session ? "Demo mode" : "Prototype";
  const body = (
    <>
      <Badge variant="secondary" className="h-auto w-fit rounded-full bg-garden-soft px-3 py-1 text-sm font-bold text-primary">{mode}</Badge>
      <dl className="grid gap-4">
        <div className={row}>
          <UserRound className="row-span-2 size-6 self-center text-primary" strokeWidth={1.75} aria-hidden="true" />
          <dt className="text-base text-muted-foreground">Preferred name</dt>
          <dd className="text-lg font-bold">June</dd>
        </div>
        <div className={row}>
          <HeartHandshake className="row-span-2 size-6 self-center text-primary" strokeWidth={1.75} aria-hidden="true" />
          <dt className="text-base text-muted-foreground">Family</dt>
          <dd className="text-lg font-bold">Maya, June’s granddaughter</dd>
        </div>
        <div className={row}>
          <Sprout className="row-span-2 size-6 self-center text-primary" strokeWidth={1.75} aria-hidden="true" />
          <dt className="text-base text-muted-foreground">A favorite topic</dt>
          <dd className="text-lg font-bold">Growing tomatoes</dd>
        </div>
      </dl>
      <Separator />
      <div className="grid gap-2 text-base text-muted-foreground">
        <h3 className="text-xl font-semibold text-foreground">Using this prototype</h3>
        <p>June, Maya, and the garden photo are fictional. Use sample information only.</p>
        <p>Captions show the latest exchange. End clears them from the screen and closes the conversation.</p>
        {session?.mode === "demo" && <p>The demo plays prerecorded replies. {session.audio_input ? "You can speak or type your message." : "Type to send a message in this demo."}</p>}
        {session?.mode === "modal" && <p>Modal processes the messages and recordings you send and supplies the voice for replies.</p>}
      </div>
    </>
  );

  return (
    <>
      <div className="md:hidden">
        <Drawer autoFocus>
          <DrawerTrigger asChild>
            <Button variant="outline" className={trigger}>
              <HeartHandshake data-icon="inline-start" strokeWidth={1.75} aria-hidden="true" /> Caregiver
            </Button>
          </DrawerTrigger>
          <DrawerContent className="overscroll-contain border-border bg-card pb-[env(safe-area-inset-bottom)] data-[vaul-drawer-direction=bottom]:max-h-[85dvh] data-[vaul-drawer-direction=bottom]:rounded-t-3xl">
            <DrawerHeader className="items-start px-5 pt-4 pb-3 text-left group-data-[vaul-drawer-direction=bottom]/drawer-content:text-left">
              <DrawerTitle className={title}>Caregiver view</DrawerTitle>
              <DrawerDescription className={description}>June’s sample profile</DrawerDescription>
            </DrawerHeader>
            <div className="grid gap-5 overflow-y-auto px-5 pb-5" data-vaul-no-drag>
              {body}
              <DrawerClose asChild><Button className={done}>Done</Button></DrawerClose>
            </div>
          </DrawerContent>
        </Drawer>
      </div>
      <div className="hidden md:block">
        <Dialog>
          <DialogTrigger asChild>
            <Button variant="outline" className={trigger}>
              <HeartHandshake data-icon="inline-start" strokeWidth={1.75} aria-hidden="true" /> Caregiver
            </Button>
          </DialogTrigger>
          <DialogContent className="max-h-[90dvh] gap-5 overflow-y-auto overscroll-contain rounded-3xl bg-card p-6 sm:max-w-lg md:p-8" showCloseButton={false}>
            <DialogHeader>
              <DialogTitle className={title}>Caregiver view</DialogTitle>
              <DialogDescription className={description}>June’s sample profile</DialogDescription>
            </DialogHeader>
            <div className="grid gap-5">
              {body}
              <DialogClose asChild><Button className={done}>Done</Button></DialogClose>
            </div>
          </DialogContent>
        </Dialog>
      </div>
    </>
  );
}
