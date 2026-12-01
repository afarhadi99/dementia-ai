"use client";

import { HeartHandshake, Sprout, UserRound } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Drawer, DrawerClose, DrawerContent, DrawerDescription, DrawerHeader, DrawerTitle, DrawerTrigger } from "@/components/ui/drawer";
import { Separator } from "@/components/ui/separator";
import type { Session } from "@/lib/gateway";

export function CaregiverPanel({ session }: { session: Session | null }) {
  const mode = session?.mode === "modal" ? "Modal voice" : session ? "Demo mode" : "Prototype";
  const body = (
    <>
      <Badge variant="secondary" className="profile-badge">{mode}</Badge>
      <dl className="profile-details">
        <div>
          <UserRound aria-hidden="true" />
          <dt>Preferred name</dt>
          <dd>June</dd>
        </div>
        <div>
          <HeartHandshake aria-hidden="true" />
          <dt>Family</dt>
          <dd>Maya, June’s granddaughter</dd>
        </div>
        <div>
          <Sprout aria-hidden="true" />
          <dt>A favorite topic</dt>
          <dd>Growing tomatoes</dd>
        </div>
      </dl>
      <Separator />
      <div className="profile-guidance">
        <h3>Using this prototype</h3>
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
            <Button variant="outline" className="caregiver-trigger">
              <HeartHandshake data-icon="inline-start" aria-hidden="true" /> Caregiver
            </Button>
          </DrawerTrigger>
          <DrawerContent className="profile-drawer">
            <DrawerHeader className="profile-header">
              <DrawerTitle className="profile-title">Caregiver view</DrawerTitle>
              <DrawerDescription className="profile-description">June’s sample profile</DrawerDescription>
            </DrawerHeader>
            <div className="profile-body" data-vaul-no-drag>
              {body}
              <DrawerClose asChild><Button className="profile-close">Done</Button></DrawerClose>
            </div>
          </DrawerContent>
        </Drawer>
      </div>
      <div className="hidden md:block">
        <Dialog>
          <DialogTrigger asChild>
            <Button variant="outline" className="caregiver-trigger">
              <HeartHandshake data-icon="inline-start" aria-hidden="true" /> Caregiver
            </Button>
          </DialogTrigger>
          <DialogContent className="profile-dialog" showCloseButton={false}>
            <DialogHeader className="profile-header">
              <DialogTitle className="profile-title">Caregiver view</DialogTitle>
              <DialogDescription className="profile-description">June’s sample profile</DialogDescription>
            </DialogHeader>
            <div className="profile-body">
              {body}
              <DialogClose asChild><Button className="profile-close">Done</Button></DialogClose>
            </div>
          </DialogContent>
        </Dialog>
      </div>
    </>
  );
}
