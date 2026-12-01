"use client";

import Image from "next/image";
import Link from "next/link";
import type { HouseholdState } from "@/lib/household-api";
import { useRef, useState, type FormEvent } from "react";
import {
  ArrowUpRight, AudioLines, Captions, CircleAlert, Flower2, Keyboard, Mic,
  Pause, Play, RotateCcw, Send, ShieldCheck, Square,
} from "lucide-react";
import { CaregiverPanel } from "@/components/caregiver-panel";
import { CompanionReminders } from "@/components/companion-reminders";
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

export function ConversationHome({ household, onAccessChanged }: {
  household?: HouseholdState;
  onAccessChanged?: () => void;
}) {
  const conversation = useConversation(!!household, onAccessChanged);
  const people = household ? household.family : demoPeople;
  const { activity, voice, session, caption, notice, playbackNotice, ended, audioInput } = conversation;
  const [composerOpen, setComposerOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const talkRef = useRef<HTMLButtonElement>(null);
  const composerTriggerRef = useRef<HTMLButtonElement>(null);
  const busy = activity === "connecting" || activity === "permission" || activity === "waiting";
  const canSubmit = activity === "idle" || activity === "ready";
  const typingOnly = !!session && !audioInput;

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

  return (
    <>
      <header className="site-header">
        <div className="page-width header-content">
          <span className="brand"><span className="brand-mark"><Flower2 aria-hidden="true" /></span> Daylily</span>
          {household
            ? <nav className="flex flex-wrap items-center gap-x-4" aria-label="Companion settings">
              {household.memory && <div className="flex flex-wrap items-center gap-x-2">
                <Link className="household-link" href="/companion/memories" aria-describedby="companion-memory-status">My memories</Link>
                <Badge variant="secondary" id="companion-memory-status">Memory {household.memory.enabled ? "on" : "off"}</Badge>
              </div>}
              {household.role === "device"
                ? <Link className="household-link" href="/household/phone?source=companion">Phone settings</Link>
                : <Link className="household-link" href="/household">Household settings</Link>}
            </nav>
            : <CaregiverPanel session={session} />}
        </div>
      </header>

      <main className="page-width home">
        <div className="welcome">
          <h1>Hello, {household ? household.profile.form_of_address || household.profile.preferred_name : "June"}.</h1>
          <p>I’m Daylily, your AI conversation companion.</p>
          {!household && <nav className="household-nav" aria-label="Household access">
            <Link className="household-link" href="/setup">Set up a household</Link>
            <Link className="household-link" href="/setup?view=login">Sign in</Link>
            <Link className="household-link" href="/setup?view=pair">Pair this device</Link>
          </nav>}
        </div>

        {household && (household.role === "device" || (household.role === "owner" && household.profile.setup_mode === "self")) &&
          <CompanionReminders householdId={household.household_id} canManage={household.role === "owner"}
            conversationBusy={!canSubmit || voice !== "silent"} onAccessChanged={onAccessChanged} />}

        <div className="home-grid">
          <section className="conversation" aria-labelledby="conversation-title">
            <div className="conversation-header">
              <h2 id="conversation-title">Conversation</h2>
              <Badge variant="outline" className="mode-badge">
                <span className="mode-dot" aria-hidden="true" />
                {household ? "Your household" : session?.mode === "modal" ? "Modal voice" : session ? "Demo mode" : "Fictional profile"}
              </Badge>
            </div>

            <div className="voice-stage" data-speaking={voice === "speaking"} data-recording={activity === "recording"}>
              <div className="voice-orb" aria-hidden="true"><AudioLines /></div>
              <p className="activity-label" role="status">{statusLabel}</p>
              {activity === "recording" && <p className="activity-note">Choose Send voice when you’re finished.</p>}
              {typingOnly && activity === "ready" && voice === "silent" && !composerOpen && <p className="activity-note">Type to send a message.</p>}
            </div>

            <div className="conversation-controls">
              <Button ref={talkRef} className="talk-button" type="button" aria-disabled={busy} onClick={handleTalk}>
                <PrimaryIcon data-icon="inline-start" aria-hidden="true" /> {primaryLabel}
              </Button>
              <div className="secondary-controls">
                <Button variant="outline" className="utility-button" type="button" disabled={!caption} aria-disabled={!canSubmit || !caption} onClick={() => canSubmit && conversation.repeat()}>
                  <RotateCcw data-icon="inline-start" aria-hidden="true" /> Repeat
                </Button>
                {!typingOnly && <Button
                  ref={composerTriggerRef}
                  variant="outline"
                  className="utility-button"
                  type="button"
                  aria-expanded={composerOpen}
                  aria-controls="composer"
                  aria-disabled={!canSubmit}
                  onClick={() => canSubmit && openComposer()}
                >
                  <Keyboard data-icon="inline-start" aria-hidden="true" /> Type
                </Button>}
                <Button variant="outline" className="utility-button end-button" type="button" disabled={activity === "idle"} onClick={handleEnd}>
                  <Square data-icon="inline-start" aria-hidden="true" /> End
                </Button>
              </div>
              {voice !== "silent" && (
                <Button variant="ghost" className="pause-button" onClick={conversation.pauseOrResume}>
                  {voice === "paused" ? <Play data-icon="inline-start" aria-hidden="true" /> : <Pause data-icon="inline-start" aria-hidden="true" />}
                  {voice === "paused" ? "Resume voice" : "Pause voice"}
                </Button>
              )}
            </div>

            {notice && <Alert className="conversation-alert">
              <CircleAlert aria-hidden="true" /> <AlertDescription>{notice}</AlertDescription>
            </Alert>}
            {playbackNotice && <p className="playback-note" role="status">{playbackNotice}</p>}

            <form id="composer" hidden={!composerOpen} className="composer" onSubmit={handleSubmit}>
              <FieldGroup>
                <Field>
                  <FieldLabel htmlFor="message">Your message</FieldLabel>
                  <div className="composer-row">
                    <Input
                      id="message"
                      ref={inputRef}
                      placeholder="Type here"
                      value={draft}
                      maxLength={800}
                      autoComplete="off"
                      onChange={(event) => setDraft(event.target.value)}
                      onKeyDown={(event) => {
                        if (event.key !== "Escape") return;
                        setComposerOpen(false);
                        (composerTriggerRef.current ?? talkRef.current)?.focus();
                      }}
                    />
                    <Button type="submit" className="send-button" aria-disabled={!canSubmit} disabled={!draft.trim()}>
                      Send <Send data-icon="inline-end" aria-hidden="true" />
                    </Button>
                  </div>
                </Field>
              </FieldGroup>
            </form>

            <section className="captions" aria-labelledby="captions-title">
              <h3 id="captions-title"><Captions aria-hidden="true" /> Captions</h3>
              <div aria-live="polite" aria-atomic="true">
                {caption ? <div className="caption-turn">
                  {caption.transcript && <p><strong>You</strong>{caption.transcript}</p>}
                  <p><strong>Daylily</strong>{caption.reply}</p>
                </div> : <p className="caption-placeholder">What we say will appear here.</p>}
              </div>
            </section>
          </section>

          <section className="people" aria-labelledby="people-title">
            <h2 id="people-title">My people</h2>
            {people.length === 0 && <p>Your shared family entries will appear here.</p>}
            {people.map((person) => <div className="shared-person" key={person.id}>
              <figure className="memory-photo">
                {person.photo_url && <Image src={person.photo_url} width={960} height={640}
                  sizes="(min-width: 48rem) 360px, 90vw" alt={person.caption || person.name} unoptimized={!!household} />}
                <figcaption>
                  <span className="person-name">{person.name}</span><span>Your {person.relationship}</span>
                  {household && person.caption && <span>{person.caption}</span>}
                </figcaption>
              </figure>
              <Button variant="outline" className="memory-action" aria-disabled={!canSubmit} onClick={() => talkAbout(person.name)}>
                Talk about {person.name} <ArrowUpRight data-icon="inline-end" aria-hidden="true" />
              </Button>
            </div>)}
          </section>
        </div>

        <footer className="site-footer"><ShieldCheck aria-hidden="true" /> {household
          ? "Local household prototype. Use sample information."
          : "Fictional profile. Use sample information only."}</footer>
      </main>
    </>
  );
}
