"use client";

import Image from "next/image";
import Link from "next/link";
import type { HouseholdState } from "@/lib/household-api";
import { useRef, useState, type FormEvent } from "react";
import {
  BookHeart, Captions, CircleAlert, Keyboard, MessageCircleHeart, Mic,
  Pause, Play, RotateCcw, Send, Settings, ShieldCheck, Smartphone, Square,
} from "lucide-react";
import { CaregiverPanel } from "@/components/caregiver-panel";
import { CompanionReminders } from "@/components/companion-reminders";
import { DemoBanner } from "@/components/companion/demo-banner";
import { HelpPanel } from "@/components/companion/help-panel";
import { VoiceIndicator } from "@/components/companion/voice-indicator";
import { SiteHeader } from "@/components/site-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { useConversation } from "@/lib/use-conversation";

const activityLabels = {
  idle: "Ready when you are",
  connecting: "Starting conversation…",
  ready: "Your turn",
  permission: "Waiting for microphone permission…",
  recording: "Listening…",
  waiting: "Preparing a reply…",
};

const demoPeople = [{ id: "sample", name: "Maya", relationship: "granddaughter",
  caption: "Maya holding a bowl of tomatoes in a garden", photo_url: "/maya-in-the-garden.webp" }];

const headerLink = "inline-flex min-h-12 items-center gap-2 rounded-lg px-3 text-base font-bold text-primary underline-offset-4 transition-colors hover:bg-muted hover:underline";
const secondaryButton = "h-auto min-h-14 flex-1 basis-0 flex-col gap-1 rounded-xl bg-card px-2 py-2 text-lg font-bold sm:flex-row sm:gap-2 sm:px-4 [&_svg:not([class*='size-'])]:size-5";
const cardShadow = "shadow-[0_1px_2px_rgb(23_35_28/0.05),0_1.5rem_3rem_-2rem_rgb(23_35_28/0.35)]";

export function ConversationHome({ household, onAccessChanged }: {
  household?: HouseholdState;
  onAccessChanged?: () => void;
}) {
  const conversation = useConversation(!!household, onAccessChanged);
  const people = household ? household.family : demoPeople;
  const { activity, voice, session, caption, notice, playbackNotice, ended, audioInput } = conversation;
  const [composerOpen, setComposerOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [helpOpen, setHelpOpen] = useState(false);
  const [answered, setAnswered] = useState(caption);
  const inputRef = useRef<HTMLInputElement>(null);
  const talkRef = useRef<HTMLButtonElement>(null);
  const composerTriggerRef = useRef<HTMLButtonElement>(null);
  const busy = activity === "connecting" || activity === "permission" || activity === "waiting";
  const canSubmit = activity === "idle" || activity === "ready";
  const typingOnly = !!session && !audioInput;

  // When a new reply asks to offer trusted contacts (the person asked for help), open the call panel.
  if (caption !== answered) {
    setAnswered(caption);
    if (conversation.lastAction === "contacts") setHelpOpen(true);
  }

  const statusLabel = activity === "ready" && voice === "speaking" ? "Daylily is speaking"
    : activity === "ready" && voice === "paused" ? "Voice paused"
    : activity === "idle" && ended ? "Conversation ended"
    : activityLabels[activity];

  function openComposer() {
    conversation.stopPlayback();
    setComposerOpen(true);
    // Wait for the composer to become visible before moving keyboard focus.
    window.requestAnimationFrame(() => inputRef.current?.focus());
  }

  function handleTalk() {
    if (busy) return;
    if (activity === "recording") conversation.sendRecording();
    else if (activity === "idle") conversation.begin();
    else if (typingOnly) openComposer();
    else void conversation.record().then((recording) => {
      if (!recording && document.activeElement === talkRef.current) openComposer();
    });
  }

  function handleEnd() {
    conversation.end();
    setDraft("");
    setComposerOpen(false);
    talkRef.current?.focus();
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || !canSubmit) return;
    if (await conversation.submit({ text })) {
      setDraft((current) => current === draft ? "" : current);
    }
  }

  function talkAbout(name: string) {
    if (!canSubmit) return;
    talkRef.current?.focus();
    void conversation.submit({ text: `Tell me about ${name}.` });
  }

  const primaryLabel = activity === "recording" ? "Send voice" : typingOnly ? "Type a message" : "Talk";
  const PrimaryIcon = activity === "recording" ? Send : typingOnly ? Keyboard : Mic;
  const name = household ? household.profile.form_of_address || household.profile.preferred_name : "June";
  const mode = household ? "Your household" : session?.mode === "modal" ? "Modal voice" : session ? "Demo mode" : "Fictional profile";

  const headerActions = household
    ? <nav className="flex flex-wrap items-center justify-end gap-x-1 gap-y-1" aria-label="Companion settings">
      {household.memory && <div className="flex flex-wrap items-center gap-x-1">
        <Link className={headerLink} href="/companion/memories" aria-describedby="companion-memory-status">
          <BookHeart className="hidden size-5 sm:block" strokeWidth={1.75} aria-hidden="true" /> My memories
        </Link>
        <Badge variant="secondary" id="companion-memory-status"
          className="h-auto rounded-full bg-garden-soft px-2.5 py-1 text-sm font-bold text-primary">
          Memory {household.memory.enabled ? "on" : "off"}
        </Badge>
      </div>}
      {household.role === "device"
        ? <Link className={headerLink} href="/household/phone?source=companion">
          <Smartphone className="hidden size-5 sm:block" strokeWidth={1.75} aria-hidden="true" /> Phone settings
        </Link>
        : <Link className={headerLink} href="/household">
          <Settings className="hidden size-5 sm:block" strokeWidth={1.75} aria-hidden="true" /> Household settings
        </Link>}
    </nav>
    : <CaregiverPanel session={session} />;

  return (
    <>
      <SiteHeader nav={false} actions={headerActions} />
      {!household && <DemoBanner />}

      <main className="page-width pt-8 pb-10 md:pt-12">
        <div className="mb-8 md:mb-10">
          <h1 className="font-display-soft text-[clamp(3rem,2.1rem+3.6vw,5.25rem)] font-medium leading-[1.02] tracking-[-0.035em]">
            Hello, {name}.
          </h1>
          <p className="mt-3 max-w-[40ch] text-xl text-muted-foreground md:text-[1.375rem]">
            I’m Daylily, your AI conversation companion.
          </p>
        </div>

        {household && (household.role === "device" || (household.role === "owner" && household.profile.setup_mode === "self")) &&
          <CompanionReminders householdId={household.household_id} canManage={household.role === "owner"}
            conversationBusy={!canSubmit || voice !== "silent"} onAccessChanged={onAccessChanged} />}

        <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)] lg:gap-8">
          <section aria-labelledby="conversation-title" className={`min-w-0 overflow-hidden rounded-3xl border bg-card ${cardShadow}`}>
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b px-5 py-4 md:px-8">
              <h2 id="conversation-title" className="text-2xl font-semibold md:text-[1.75rem]">Conversation</h2>
              <Badge variant="outline"
                className="h-auto max-w-full gap-2 rounded-full border-border bg-background px-3 py-1 text-sm font-bold whitespace-normal text-foreground">
                <span className="size-2 shrink-0 rounded-full bg-primary" aria-hidden="true" />
                {mode}
              </Badge>
            </div>

            <div className="px-5 pt-8 pb-6 md:px-10 md:pt-10">
              <div className="flex flex-col items-center text-center" data-speaking={voice === "speaking"} data-recording={activity === "recording"}>
                <VoiceIndicator listening={activity === "recording"} speaking={voice === "speaking"} />
                <p className="mt-6 text-2xl font-bold md:text-[1.75rem]" role="status">{statusLabel}</p>
                {activity === "recording" && <p className="mt-1 text-lg text-muted-foreground">Choose Send voice when you’re finished.</p>}
                {typingOnly && activity === "ready" && voice === "silent" && !composerOpen && <p className="mt-1 text-lg text-muted-foreground">Type to send a message.</p>}
              </div>

              <div className="mx-auto mt-7 grid w-full max-w-xl gap-3">
                <Button ref={talkRef} type="button" aria-disabled={busy} onClick={handleTalk}
                  className="h-auto min-h-16 gap-3 rounded-2xl px-6 py-3 text-2xl font-bold whitespace-normal shadow-[inset_0_1px_0_rgb(255_255_255/0.12),0_0.75rem_1.5rem_-0.75rem_rgb(36_65_47/0.55)] hover:bg-primary/90 md:min-h-20 md:text-[1.75rem] [&_svg:not([class*='size-'])]:size-7">
                  <PrimaryIcon data-icon="inline-start" strokeWidth={1.75} aria-hidden="true" /> {primaryLabel}
                </Button>
                <div className="flex gap-3">
                  <Button variant="outline" className={secondaryButton} type="button" disabled={!caption} aria-disabled={!canSubmit || !caption} onClick={() => canSubmit && conversation.repeat()}>
                    <RotateCcw data-icon="inline-start" strokeWidth={1.75} aria-hidden="true" /> Repeat
                  </Button>
                  {!typingOnly && <Button
                    ref={composerTriggerRef}
                    variant="outline"
                    className={secondaryButton}
                    type="button"
                    aria-expanded={composerOpen}
                    aria-controls="composer"
                    aria-disabled={!canSubmit}
                    onClick={() => canSubmit && openComposer()}
                  >
                    <Keyboard data-icon="inline-start" strokeWidth={1.75} aria-hidden="true" /> Type
                  </Button>}
                  <Button variant="outline" className={secondaryButton} type="button" disabled={activity === "idle"} onClick={handleEnd}>
                    <Square data-icon="inline-start" strokeWidth={1.75} aria-hidden="true" /> End
                  </Button>
                </div>
                <HelpPanel contacts={household?.contacts ?? []} demo={!household} open={helpOpen} onOpenChange={setHelpOpen} />
                {voice !== "silent" && (
                  <Button variant="ghost" className="mx-auto h-auto min-h-12 gap-2 px-4 text-lg font-bold text-primary [&_svg:not([class*='size-'])]:size-5" onClick={conversation.pauseOrResume}>
                    {voice === "paused" ? <Play data-icon="inline-start" strokeWidth={1.75} aria-hidden="true" /> : <Pause data-icon="inline-start" strokeWidth={1.75} aria-hidden="true" />}
                    {voice === "paused" ? "Resume voice" : "Pause voice"}
                  </Button>
                )}
              </div>

              {notice && <Alert className="mx-auto mt-6 max-w-xl items-start gap-x-3 rounded-xl border-bloom-ink/30 bg-bloom-soft px-4 py-3 text-foreground *:[svg]:text-bloom-ink *:[svg:not([class*='size-'])]:size-5">
                <CircleAlert aria-hidden="true" /> <AlertDescription className="text-base text-foreground">{notice}</AlertDescription>
              </Alert>}
              {playbackNotice && <p className="mx-auto mt-4 max-w-xl text-center text-lg text-muted-foreground" role="status">{playbackNotice}</p>}

              <form id="composer" hidden={!composerOpen} className="mx-auto mt-6 max-w-xl" onSubmit={handleSubmit}>
                <FieldGroup>
                  <Field>
                    <FieldLabel htmlFor="message" className="text-lg font-bold">Your message</FieldLabel>
                    <div className="flex flex-wrap gap-3">
                      <Input
                        id="message"
                        ref={inputRef}
                        placeholder="Type here"
                        value={draft}
                        maxLength={800}
                        autoComplete="off"
                        className="h-14 min-w-0 flex-[1_1_12rem] rounded-xl bg-background px-4 text-lg md:text-lg"
                        onChange={(event) => setDraft(event.target.value)}
                        onKeyDown={(event) => {
                          if (event.key !== "Escape") return;
                          setComposerOpen(false);
                          (composerTriggerRef.current ?? talkRef.current)?.focus();
                        }}
                      />
                      <Button type="submit" className="h-14 gap-2 rounded-xl px-6 text-lg font-bold hover:bg-primary/90 [&_svg:not([class*='size-'])]:size-5" aria-disabled={!canSubmit} disabled={!draft.trim()}>
                        Send <Send data-icon="inline-end" strokeWidth={1.75} aria-hidden="true" />
                      </Button>
                    </div>
                  </Field>
                </FieldGroup>
              </form>

              <section aria-labelledby="captions-title" className="paper-grain mt-8 rounded-2xl border bg-background px-5 py-6 [overflow-wrap:anywhere] md:mt-10 md:px-8 md:py-8">
                <h3 id="captions-title" className="flex items-center gap-2 font-sans text-base font-bold tracking-normal text-muted-foreground">
                  <Captions className="size-5" strokeWidth={1.75} aria-hidden="true" /> Captions
                </h3>
                <div aria-live="polite" aria-atomic="true" className="mt-4">
                  {caption ? <div className="grid gap-6">
                    {caption.transcript && <p className="border-l-4 border-border pl-4 text-xl leading-relaxed md:pl-5 md:text-[1.375rem]">
                      <strong className="mb-1 block text-base font-bold text-muted-foreground">You</strong>{caption.transcript}
                    </p>}
                    <p className="border-l-4 border-bloom pl-4 text-[1.375rem] leading-relaxed md:pl-5 md:text-2xl">
                      <strong className="mb-1 block text-base font-bold text-bloom-ink">Daylily</strong>{caption.reply}
                    </p>
                  </div> : <p className="font-heading text-xl text-muted-foreground italic md:text-[1.375rem]">What we say will appear here.</p>}
                </div>
              </section>
            </div>
          </section>

          <section aria-labelledby="people-title" className="min-w-0 rounded-3xl border bg-paper-deep/60 p-5 md:p-7">
            <h2 id="people-title" className="text-2xl font-semibold md:text-[1.75rem]">My people</h2>
            {people.length === 0 && <p className="mt-3 text-lg text-muted-foreground">Your shared family entries will appear here.</p>}
            {people.length > 0 && <ul className="mt-5 grid gap-6 sm:grid-cols-2 lg:grid-cols-1">
              {people.map((person, index) => <li key={person.id} className={`flex flex-col rounded-2xl bg-card p-3 pb-4 ring-1 ring-border/80 ${cardShadow}`}>
                <figure className="m-0">
                  {person.photo_url && <Image src={person.photo_url} width={960} height={640}
                    sizes="(min-width: 64rem) 360px, (min-width: 40rem) 45vw, 90vw" alt={person.caption || person.name} unoptimized={!!household}
                    loading={index === 0 ? "eager" : undefined}
                    className="block aspect-[4/3] h-auto w-full rounded-xl bg-muted object-cover object-[50%_39%]" />}
                  <figcaption className="grid gap-0.5 px-2 pt-4">
                    <span className="font-display-soft text-3xl leading-tight font-medium text-foreground">{person.name}</span>
                    <span className="text-lg text-muted-foreground">Your {person.relationship}</span>
                    {household && person.caption && <span className="mt-1 text-base text-muted-foreground">{person.caption}</span>}
                  </figcaption>
                </figure>
                <Button variant="outline" className="mx-2 mt-4 h-auto min-h-14 justify-start gap-3 rounded-xl bg-card px-4 py-2 text-lg font-bold whitespace-normal [&_svg:not([class*='size-'])]:size-5"
                  aria-disabled={!canSubmit} onClick={() => talkAbout(person.name)}>
                  <MessageCircleHeart data-icon="inline-start" className="text-primary" strokeWidth={1.75} aria-hidden="true" /> Talk about {person.name}
                </Button>
              </li>)}
            </ul>}
          </section>
        </div>

        <p className="mt-10 flex items-start gap-2 text-base text-muted-foreground">
          <ShieldCheck className="mt-0.5 size-5 shrink-0 text-primary" strokeWidth={1.75} aria-hidden="true" />
          <span>{household
            ? "Local household prototype. Use sample information."
            : "Fictional profile. Use sample information only."} Daylily is not a medical device and doesn’t give medical advice.</span>
        </p>
      </main>
    </>
  );
}
