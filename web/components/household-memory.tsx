"use client";

import { ArrowLeft, BookHeart, Brain, Pencil } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { fieldText, FormProblem, HouseholdEditor, HouseholdFrame } from "@/components/household-shared";
import { dangerQuietActionClass, EmptyNote, helpClass, labelClass, outlineActionClass, PageIntro, Panel, PanelHeader, primaryActionClass, SwitchGlyph, textareaClass } from "@/components/household/ui";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";
import { householdApi, householdDate, HouseholdError, householdErrorMessage, type MemoryNote, type MemoryState } from "@/lib/household-api";
import { cn } from "@/lib/utils";

type Access = { kind: "loading" | "unavailable" } | { kind: "open"; memory: MemoryState } | { kind: "error"; message: string };

function NoteField({ note }: { note: MemoryNote }) {
  const id = useId();
  const [draft, setDraft] = useState(note.content);
  const [version] = useState(note.version);
  const changed = version !== note.version;
  return <Field className="gap-2">
    <FieldLabel htmlFor={id} className={labelClass}>Memory note</FieldLabel>
    <Textarea name="content" id={id} maxLength={300} value={draft} onChange={(event) => setDraft(event.target.value)} aria-describedby={`${id}-hint`} required className={cn(textareaClass, "text-lg md:text-lg")} />
    <input type="hidden" name="version" value={version} readOnly />
    <FieldDescription id={`${id}-hint`} className={helpClass}>Use up to 300 characters for a short personal interest or story.</FieldDescription>
    {changed && <FormProblem message="This note changed. Cancel and open it again to edit the latest version." />}
  </Field>;
}

export function MemoryScreen() {
  const [access, setAccess] = useState<Access>({ kind: "loading" });
  const [notice, setNotice] = useState("");
  const request = useRef<AbortController | null>(null);
  const notesHeading = useRef<HTMLHeadingElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);

  const read = useCallback(() => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    void householdApi.getMemories(controller.signal).then((memory) => {
      if (!controller.signal.aborted) setAccess({ kind: "open", memory });
    }, (error: unknown) => {
      if (controller.signal.aborted) return;
      if (error instanceof HouseholdError && (error.status === 401 || error.status === 403)) {
        setAccess({ kind: "unavailable" });
      } else {
        setAccess({ kind: "error", message: householdErrorMessage(error) });
      }
    });
  }, []);

  useEffect(() => {
    function clearWhenHidden() {
      request.current?.abort();
      setAccess({ kind: "loading" });
      setNotice("");
    }
    function checkVisible() {
      if (document.visibilityState === "visible") read();
    }
    read();
    const timer = window.setInterval(checkVisible, 10_000);
    window.addEventListener("focus", checkVisible);
    window.addEventListener("pagehide", clearWhenHidden);
    window.addEventListener("pageshow", checkVisible);
    document.addEventListener("visibilitychange", checkVisible);
    return () => {
      request.current?.abort();
      window.clearInterval(timer);
      window.removeEventListener("focus", checkVisible);
      window.removeEventListener("pagehide", clearWhenHidden);
      window.removeEventListener("pageshow", checkVisible);
      document.removeEventListener("visibilitychange", checkVisible);
    };
  }, [read]);

  function update(apply: (memory: MemoryState) => MemoryState, message: string) {
    request.current?.abort();
    setAccess((current) => current.kind === "open" ? { kind: "open", memory: apply(current.memory) } : current);
    setNotice(message);
  }

  async function correct(note: MemoryNote, fields: FormData) {
    const content = fieldText(fields, "content");
    const version = Number(fields.get("version"));
    try {
      await householdApi.correctMemory(note.id, content, version);
    } catch (error) {
      if (error instanceof HouseholdError && [401, 403, 409].includes(error.status)) read();
      throw error;
    }
    update((current) => ({ ...current, notes: current.notes.map((item) => item.id === note.id ? { ...item, content, version: item.version + 1 } : item) }), "Memory updated.");
    read();
  }

  async function forget(note: MemoryNote) {
    await householdApi.removeMemory(note.id);
    update((current) => ({ ...current, notes: current.notes.filter((item) => item.id !== note.id) }), "Memory forgotten.");
    window.requestAnimationFrame(() => notesHeading.current?.focus());
  }

  return (
    <HouseholdFrame actions={<Button asChild variant="outline" className={outlineActionClass}><Link href="/companion"><ArrowLeft data-icon="inline-start" aria-hidden="true" /> Back to companion</Link></Button>}>
      <div className="memory-settings mx-auto w-full max-w-3xl">
        <PageIntro
          eyebrow="Your companion"
          title="My memories"
          description="Choose what Daylily remembers for your next conversation."
        />
        <p className="sr-only" role="status">{notice}</p>
        {access.kind === "loading" && <p role="status" className="text-lg text-muted-foreground">Opening your memories…</p>}
        {access.kind === "unavailable" && <FormProblem message="Open My memories from your own companion or a paired device with profile sharing on." />}
        {access.kind === "error" && <Panel className="grid justify-items-start gap-4" aria-label="Memories unavailable">
          <FormProblem message={access.message} />
          <Button className={primaryActionClass} onClick={() => { setAccess({ kind: "loading" }); read(); }}>Try again</Button>
        </Panel>}

        {access.kind === "open" && <div className="memory-settings-cards grid gap-8">
          <Panel tone="garden" className="grid gap-5" aria-labelledby="remembering-title">
            <PanelHeader id="remembering-title" icon={Brain} title="Remembering across conversations" />
            <div className="flex items-center gap-4 rounded-2xl border border-primary/15 bg-card/85 p-4 sm:p-5">
              <SwitchGlyph on={access.memory.enabled} size="lg" />
              <p className="text-xl font-bold">Memory is {access.memory.enabled ? "on" : "off"}</p>
            </div>
            <p className="max-w-[62ch] text-lg leading-relaxed">When memory is on, Daylily can save short interests you mention and notes you ask it to remember. These notes are available on your companion and its authorized paired devices.</p>
            <p className="household-subtext text-lg text-muted-foreground">{access.memory.enabled ? "Try saying “Remember that I like gardening.”" : "You can keep talking with memory off. Any saved notes are still available below."}</p>
            <div>
              <HouseholdEditor
                key={String(access.memory.enabled)}
                trigger={<Button ref={toggle} variant={access.memory.enabled ? "outline" : "default"} className={access.memory.enabled ? cn(outlineActionClass, "min-h-12 px-5") : primaryActionClass}>Turn memory {access.memory.enabled ? "off" : "on"}</Button>}
                title={`Turn memory ${access.memory.enabled ? "off" : "on"}?`}
                description={access.memory.enabled
                  ? "Daylily will stop saving and using notes from conversation. You can still review, edit, or forget them here."
                  : "Daylily may save short notes and use a cloud search service to find them by meaning when you ask. You can edit or forget a saved note here at any time."}
                saveLabel={`Turn memory ${access.memory.enabled ? "off" : "on"}`}
                onSave={async () => {
                  const enabled = !access.memory.enabled;
                  await householdApi.setMemory(enabled);
                  update((current) => ({ ...current, enabled }), `Memory ${enabled ? "on" : "off"}.`);
                  window.requestAnimationFrame(() => toggle.current?.focus());
                }}
              />
            </div>
          </Panel>

          <section className="grid gap-5" aria-labelledby="notes-title">
            <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <h2 id="notes-title" tabIndex={-1} ref={notesHeading} className="flex items-center gap-3 font-heading text-[1.75rem] font-semibold leading-tight">
                <BookHeart aria-hidden="true" strokeWidth={1.75} className="size-6 text-primary" /> Saved notes
              </h2>
              {access.memory.notes.length > 0 && <p className="text-muted-foreground">{access.memory.notes.length === 1 ? "1 note" : `${access.memory.notes.length} notes`}</p>}
            </div>
            {access.memory.notes.length === 0 ? <EmptyNote className="text-lg">You don’t have any saved notes yet.</EmptyNote> : <ul className="household-list memory-list grid gap-4">
              {access.memory.notes.map((note) => <li key={note.id}
                className="relative grid gap-4 overflow-hidden rounded-2xl border border-border bg-card py-5 pr-5 pl-7 shadow-[0_16px_34px_-26px_rgb(23_35_28/0.5)] before:absolute before:inset-y-0 before:left-0 before:w-1.5 before:bg-bloom/70 sm:py-6 sm:pr-6 sm:pl-8">
                <div className="grid gap-2">
                  <h3 className="font-heading text-[1.375rem] font-medium leading-snug [overflow-wrap:anywhere]">{note.content}</h3>
                  <p className="text-[0.9375rem] text-muted-foreground">Updated <time dateTime={new Date(note.updated_at * 1000).toISOString()}>{householdDate(note.updated_at)}</time></p>
                </div>
                <div className="household-actions flex flex-wrap gap-2">
                  <HouseholdEditor
                    trigger={<Button variant="outline" className={outlineActionClass} aria-label={`Edit note: ${note.content}`}><Pencil data-icon="inline-start" aria-hidden="true" /> Edit note</Button>}
                    title="Edit this memory"
                    description="Change the note to the way you remember it."
                    onSave={(fields) => correct(note, fields)}
                  ><NoteField note={note} /></HouseholdEditor>
                  <HouseholdEditor
                    trigger={<Button variant="ghost" className={dangerQuietActionClass} aria-label={`Forget note: ${note.content}`}>Forget note</Button>}
                    title="Forget this note?"
                    description="Daylily will remove this saved note from your memories."
                    saveLabel="Forget note"
                    danger
                    onSave={() => forget(note)}
                  ><blockquote className="memory-forget-quote rounded-xl border-l-4 border-bloom/70 bg-muted/70 px-4 py-3 font-heading text-lg [overflow-wrap:anywhere]">{note.content}</blockquote></HouseholdEditor>
                </div>
              </li>)}
            </ul>}
          </section>
        </div>}
      </div>
    </HouseholdFrame>
  );
}
