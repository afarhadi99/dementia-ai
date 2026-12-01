"use client";

import { ArrowLeft, BookHeart, Brain } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { fieldText, FormProblem, HouseholdEditor, HouseholdFrame } from "@/components/household-shared";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, FieldDescription, FieldLabel } from "@/components/ui/field";
import { Textarea } from "@/components/ui/textarea";
import { householdApi, householdDate, HouseholdError, householdErrorMessage, type MemoryNote, type MemoryState } from "@/lib/household-api";

type Access = { kind: "loading" | "unavailable" } | { kind: "open"; memory: MemoryState } | { kind: "error"; message: string };

function NoteField({ note }: { note: MemoryNote }) {
  const id = useId();
  const [draft, setDraft] = useState(note.content);
  const [version] = useState(note.version);
  const changed = version !== note.version;
  return <Field>
    <FieldLabel htmlFor={id}>Memory note</FieldLabel>
    <Textarea name="content" id={id} maxLength={300} value={draft} onChange={(event) => setDraft(event.target.value)} aria-describedby={`${id}-hint`} required />
    <input type="hidden" name="version" value={version} readOnly />
    <FieldDescription id={`${id}-hint`}>Use up to 300 characters for a short personal interest or story.</FieldDescription>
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
    <HouseholdFrame actions={<Button asChild variant="outline"><Link href="/companion"><ArrowLeft data-icon="inline-start" aria-hidden="true" /> Back to companion</Link></Button>}>
      <div className="memory-settings">
        <header className="household-intro">
          <h1>My memories</h1>
          <p>Choose what Daylily remembers for your next conversation.</p>
        </header>
        <p className="sr-only" role="status">{notice}</p>
        {access.kind === "loading" && <p role="status">Opening your memories…</p>}
        {access.kind === "unavailable" && <FormProblem message="Open My memories from your own companion or a paired device with profile sharing on." />}
        {access.kind === "error" && <div className="household-card household-section">
          <FormProblem message={access.message} />
          <div><Button onClick={() => { setAccess({ kind: "loading" }); read(); }}>Try again</Button></div>
        </div>}

        {access.kind === "open" && <div className="memory-settings-cards">
          <section className="household-card household-section" aria-labelledby="remembering-title">
            <div className="household-section-head">
              <div><h2 id="remembering-title"><Brain aria-hidden="true" /> Remembering across conversations</h2></div>
              <Badge variant="secondary">Memory {access.memory.enabled ? "on" : "off"}</Badge>
            </div>
            <p>When memory is on, Daylily can save short interests you mention and notes you ask it to remember. These notes are available on your companion and its authorized paired devices.</p>
            <p className="household-subtext">{access.memory.enabled ? "Try saying “Remember that I like gardening.”" : "You can keep talking with memory off. Any saved notes are still available below."}</p>
            <div className="household-actions">
              <HouseholdEditor
                key={String(access.memory.enabled)}
                trigger={<Button ref={toggle} variant="outline">Turn memory {access.memory.enabled ? "off" : "on"}</Button>}
                title={`Turn memory ${access.memory.enabled ? "off" : "on"}?`}
                description={access.memory.enabled
                  ? "Daylily will stop saving and using notes from conversation. You can still review, edit, or forget them here."
                  : "Daylily may save short interests you share and bring them up in a later conversation. You can edit or forget any saved note here."}
                saveLabel={`Turn memory ${access.memory.enabled ? "off" : "on"}`}
                onSave={async () => {
                  const enabled = !access.memory.enabled;
                  await householdApi.setMemory(enabled);
                  update((current) => ({ ...current, enabled }), `Memory ${enabled ? "on" : "off"}.`);
                  window.requestAnimationFrame(() => toggle.current?.focus());
                }}
              />
            </div>
          </section>

          <section className="household-card household-section" aria-labelledby="notes-title">
            <div className="household-section-head"><h2 id="notes-title" tabIndex={-1} ref={notesHeading}><BookHeart aria-hidden="true" /> Saved notes</h2></div>
            {access.memory.notes.length === 0 ? <p className="household-empty">You don’t have any saved notes yet.</p> : <ul className="household-list memory-list">
              {access.memory.notes.map((note) => <li key={note.id}>
                <div><h3>{note.content}</h3><p>Updated <time dateTime={new Date(note.updated_at * 1000).toISOString()}>{householdDate(note.updated_at)}</time></p></div>
                <div className="household-actions">
                  <HouseholdEditor
                    trigger={<Button variant="outline" aria-label={`Edit note: ${note.content}`}>Edit note</Button>}
                    title="Edit this memory"
                    description="Change the note to the way you remember it."
                    onSave={(fields) => correct(note, fields)}
                  ><NoteField note={note} /></HouseholdEditor>
                  <HouseholdEditor
                    trigger={<Button variant="ghost" aria-label={`Forget note: ${note.content}`}>Forget note</Button>}
                    title="Forget this note?"
                    description="Daylily will remove this saved note from your memories."
                    saveLabel="Forget note"
                    danger
                    onSave={() => forget(note)}
                  ><p className="memory-forget-quote">{note.content}</p></HouseholdEditor>
                </div>
              </li>)}
            </ul>}
          </section>
        </div>}
      </div>
    </HouseholdFrame>
  );
}
