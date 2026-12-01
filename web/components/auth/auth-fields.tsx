"use client";

import { ArrowRight, ChevronDown, Eye, EyeOff, TriangleAlert } from "lucide-react";
import { useEffect, useId, useRef, useState, type ComponentProps, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { householdErrorMessage, type HouseholdState } from "@/lib/household-api";
import { cn } from "@/lib/utils";

const inputClass = cn(
  "h-12 w-full min-w-0 rounded-xl border border-input bg-card px-4 text-[1.0625rem] text-foreground",
  "transition-colors placeholder:text-muted-foreground hover:border-foreground/60",
  "focus-visible:border-primary aria-invalid:border-destructive",
);

const labelClass = "text-base font-bold leading-snug text-foreground";
const hintClass = "text-base leading-normal text-muted-foreground";

type InputProps = Omit<ComponentProps<"input">, "id"> & { label: string; description?: ReactNode; labelAside?: ReactNode };

/** Label above a large input, with optional helper text linked by aria-describedby. */
export function AuthField({ label, description, labelAside, className, ...props }: InputProps) {
  const id = useId();
  const hint = description ? `${id}-hint` : undefined;
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <label htmlFor={id} className={labelClass}>{label}</label>
        {labelAside}
      </div>
      <input id={id} aria-describedby={hint} className={cn(inputClass, className)} {...props} />
      {description && <p id={hint} className={hintClass}>{description}</p>}
    </div>
  );
}

/** Password input with a show/hide toggle that keeps a 44px target inside the field. */
export function PasswordField({ label, description, labelAside, ...props }: Omit<InputProps, "type">) {
  const id = useId();
  const hint = description ? `${id}-hint` : undefined;
  const [visible, setVisible] = useState(false);
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <label htmlFor={id} className={labelClass}>{label}</label>
        {labelAside}
      </div>
      <div className="relative">
        <input id={id} type={visible ? "text" : "password"} aria-describedby={hint} className={cn(inputClass, "pr-24")}
          autoCapitalize="none" autoCorrect="off" spellCheck={false} {...props} />
        <button type="button" onClick={() => setVisible((shown) => !shown)} aria-controls={id} aria-pressed={visible}
          className="absolute top-1/2 right-0.5 inline-flex h-11 -translate-y-1/2 items-center gap-1.5 rounded-[0.625rem] px-3 text-base font-bold text-primary hover:bg-muted">
          {visible ? <EyeOff className="size-5" strokeWidth={1.75} aria-hidden="true" /> : <Eye className="size-5" strokeWidth={1.75} aria-hidden="true" />}
          {visible ? "Hide" : "Show"}<span className="sr-only"> password</span>
        </button>
      </div>
      {description && <p id={hint} className={hintClass}>{description}</p>}
    </div>
  );
}

const timeZones = [
  ["America/New_York", "Eastern"],
  ["America/Chicago", "Central"],
  ["America/Denver", "Mountain"],
  ["America/Phoenix", "Arizona"],
  ["America/Los_Angeles", "Pacific"],
  ["America/Anchorage", "Alaska"],
  ["Pacific/Honolulu", "Hawaii"],
  ["America/Puerto_Rico", "Atlantic"],
  ["Pacific/Guam", "Chamorro"],
  ["Pacific/Pago_Pago", "Samoa"],
  ["UTC", "UTC"],
];

/** Native select (best for screen readers and phones), styled to match the inputs. */
export function TimeZoneSelect({ description }: { description?: string }) {
  const id = useId();
  const hint = description ? `${id}-hint` : undefined;
  return (
    <div className="grid gap-2">
      <label htmlFor={id} className={labelClass}>Time zone</label>
      <div className="relative">
        <select id={id} name="timezone" required defaultValue="" aria-describedby={hint}
          className={cn(inputClass, "appearance-none pr-12")}>
          <option value="" disabled>Choose a time zone</option>
          {timeZones.map(([zone, label]) => <option key={zone} value={zone}>{label}</option>)}
        </select>
        <ChevronDown className="pointer-events-none absolute top-1/2 right-4 size-5 -translate-y-1/2 text-muted-foreground" strokeWidth={1.75} aria-hidden="true" />
      </div>
      {description && <p id={hint} className={hintClass}>{description}</p>}
    </div>
  );
}

/** Large checkbox row: the whole card is the label's hit area. */
export function CheckRow({ name, title, description }: { name: string; title: string; description: string }) {
  const id = useId();
  return (
    <div className="flex gap-4 rounded-2xl border border-border bg-background/70 p-4 has-[:checked]:border-primary/40 has-[:checked]:bg-garden-soft/60 sm:p-5">
      <input id={id} type="checkbox" name={name} aria-describedby={`${id}-hint`}
        className="mt-0.5 size-6 shrink-0 cursor-pointer accent-primary" />
      <div className="grid gap-1.5">
        <label htmlFor={id} className={cn(labelClass, "cursor-pointer")}>{title}</label>
        <p id={`${id}-hint`} className={hintClass}>{description}</p>
      </div>
    </div>
  );
}

export type Problem = { message: string; key: number };

/** Error summary at the top of a form. It takes focus when shown so it is read straight away. */
export function FormAlert({ problem }: { problem: Problem | null }) {
  if (!problem) return null;
  return <FocusedAlert key={problem.key} message={problem.message} />;
}

function FocusedAlert({ message }: { message: string }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { ref.current?.focus(); }, []);
  return (
    <div ref={ref} tabIndex={-1} role="alert"
      className="flex gap-3 rounded-2xl border border-destructive/35 bg-card p-4 text-foreground focus-visible:outline-destructive">
      <TriangleAlert className="mt-0.5 size-5 shrink-0 text-destructive" strokeWidth={1.75} aria-hidden="true" />
      <div>
        <p className="font-bold text-destructive">That didn’t work</p>
        <p className="mt-0.5">{message}</p>
      </div>
    </div>
  );
}

export function SubmitButton({ pending, children }: { pending: boolean; children: ReactNode }) {
  return (
    <Button type="submit" disabled={pending} className="h-12 w-full gap-2 rounded-xl text-[1.0625rem] font-bold">
      {pending ? "Working…" : <>{children} <ArrowRight className="size-5" strokeWidth={1.75} aria-hidden="true" /></>}
    </Button>
  );
}

/**
 * Shared submit flow: clears the last error, marks the form busy, and on success opens the
 * companion (paired devices) or the household page (people).
 */
export function useAccessSubmit() {
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);

  async function run(action: () => Promise<HouseholdState>) {
    if (pending) return;
    setProblem(null);
    setPending(true);
    try {
      const state = await action();
      window.location.replace(state.role === "device" ? "/companion" : "/household");
    } catch (error) {
      setProblem({ message: householdErrorMessage(error), key: Date.now() });
      setPending(false);
    }
  }

  return { pending, problem, run };
}

export function fieldText(fields: FormData, name: string) {
  return String(fields.get(name) ?? "").trim();
}
