"use client";

import { Copy, ShieldCheck, TriangleAlert } from "lucide-react";
import { useId, useRef, useState, useSyncExternalStore, type ComponentProps, type FormEvent, type ReactElement, type ReactNode } from "react";
import { checkboxClass, dangerSolidClass, helpClass, inputClass, labelClass, outlineActionClass, primaryActionClass, selectClass } from "@/components/household/ui";
import { SiteHeader } from "@/components/site-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Drawer, DrawerContent, DrawerDescription, DrawerHeader, DrawerTitle, DrawerTrigger } from "@/components/ui/drawer";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { householdDate, householdErrorMessage, type AccessCode, type HouseholdProfile } from "@/lib/household-api";
import { cn } from "@/lib/utils";

export const consentTitle = "Share the profile with paired devices";
export const consentDescription = "Allow paired devices to show the preferred name, form of address, family details and approved photos, and let Daylily use these details in local conversation. Paired devices can also show and read any medication reminders the household approves. Turning sharing off pauses reminders on the companion.";

export function HouseholdFrame({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="household-area flex min-h-dvh flex-col bg-background">
      <SiteHeader nav={false} actions={actions
        ? <nav className="household-actions flex flex-wrap items-center justify-end gap-2" aria-label="Account">{actions}</nav>
        : false} />
      <main className="household-content page-width min-w-0 flex-1 pt-8 pb-16 md:pt-14 md:pb-24" id="household-main">{children}</main>
      <footer className="household-footer border-t border-border bg-paper-deep/50">
        <p className="page-width flex items-start gap-2.5 py-5 text-[0.9375rem] text-muted-foreground">
          <ShieldCheck aria-hidden="true" strokeWidth={1.75} className="mt-0.5 size-[1.125rem] shrink-0 text-primary" />
          <span>Prototype. Use sample information only. Daylily is not a medical device and does not give medical advice.</span>
        </p>
      </footer>
    </div>
  );
}

export function FormProblem({ message }: { message: string }) {
  return (
    <Alert className="household-problem rounded-2xl border-destructive/35 bg-destructive/[0.06] px-4 py-3.5 text-destructive [&>svg]:size-5 [&>svg]:translate-y-0.5">
      <TriangleAlert aria-hidden="true" strokeWidth={1.75} />
      <AlertDescription className="text-base font-semibold text-destructive">{message}</AlertDescription>
    </Alert>
  );
}

export function TextField({ label, description, className, ...props }: ComponentProps<typeof Input> & { label: string; description?: string }) {
  const id = useId();
  return (
    <Field data-invalid={props["aria-invalid"] ? true : undefined} className="gap-2">
      <FieldLabel htmlFor={id} className={labelClass}>{label}</FieldLabel>
      <Input id={id} aria-describedby={description ? `${id}-description` : undefined} {...props}
        className={cn(inputClass, props.type === "file" && "h-auto min-h-12 py-2.5 file:mr-3 file:h-8 file:rounded-md file:bg-garden-soft file:px-3 file:text-[0.9375rem] file:font-bold file:text-primary", className)} />
      {description && <FieldDescription id={`${id}-description`} className={helpClass}>{description}</FieldDescription>}
    </Field>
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

export function timeZoneLabel(timezone: string) {
  return timeZones.find(([zone]) => zone === timezone)?.[1] ?? timezone.replaceAll("_", " ");
}

export function TimeZoneField({ defaultValue, description }: { defaultValue?: string; description?: string }) {
  const zoneId = useId();
  return <Field className="gap-2">
    <FieldLabel htmlFor={zoneId} className={labelClass}>Time zone</FieldLabel>
    <select id={zoneId} name="timezone" required defaultValue={defaultValue ?? ""} aria-describedby={description ? `${zoneId}-hint` : undefined} className={selectClass}>
      <option value="" disabled>Choose a time zone</option>
      {defaultValue && !timeZones.some(([key]) => key === defaultValue) && <option value={defaultValue}>{timeZoneLabel(defaultValue)}</option>}
      {timeZones.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select>
    {description && <FieldDescription id={`${zoneId}-hint`} className={helpClass}>{description}</FieldDescription>}
  </Field>;
}

export function ProfileFields({ profile, assisted = false }: { profile?: HouseholdProfile; assisted?: boolean }) {
  return (
    <FieldGroup className="household-fields gap-5">
      <TextField label="Preferred name" name="preferred_name" maxLength={80} required defaultValue={profile?.preferred_name} />
      <TimeZoneField defaultValue={profile?.timezone} />
      <TextField label={assisted ? "How should Daylily address them? (optional)" : "How should Daylily address you? (optional)"} name="form_of_address" maxLength={80} defaultValue={profile?.form_of_address} description="Leave blank to use the preferred name." />
    </FieldGroup>
  );
}

/** A bordered checkbox row: the whole row reads as one choice. */
export function CheckRow({ id, label, description, descriptionId, className, ...props }: ComponentProps<"input"> & {
  id: string;
  label: ReactNode;
  description?: ReactNode;
  descriptionId?: string;
}) {
  return (
    <Field orientation="horizontal"
      className={cn("household-check items-start gap-3.5 rounded-2xl border border-primary/15 bg-garden-soft/60 p-4 has-[:checked]:border-primary/35", className)}>
      <input id={id} type="checkbox" className={checkboxClass} {...props} />
      <div className="grid min-w-0 gap-1">
        <FieldLabel htmlFor={id} className={cn(labelClass, "cursor-pointer")}>{label}</FieldLabel>
        {description && <FieldDescription id={descriptionId} className={helpClass}>{description}</FieldDescription>}
      </div>
    </Field>
  );
}

export function ProfileConsent({ defaultChecked = false }: { defaultChecked?: boolean }) {
  const id = useId();
  return <CheckRow id={id} name="consent" defaultChecked={defaultChecked} aria-describedby={`${id}-description`}
    label={consentTitle} description={consentDescription} descriptionId={`${id}-description`} />;
}

function subscribeToViewport(callback: () => void) {
  const media = window.matchMedia("(min-width: 48rem)");
  media.addEventListener("change", callback);
  return () => media.removeEventListener("change", callback);
}

export function HouseholdEditor({ trigger, title, description, children, onSave, saveLabel = "Save", danger = false, focusHeading = false }: {
  trigger: ReactElement;
  title: string;
  description: string;
  children?: ReactNode;
  onSave: (fields: FormData) => Promise<void>;
  saveLabel?: string;
  danger?: boolean;
  focusHeading?: boolean;
}) {
  const wide = useSyncExternalStore(subscribeToViewport, () => window.matchMedia("(min-width: 48rem)").matches, () => false);
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);

  function autofocus(event: Event) {
    if (!focusHeading) return;
    event.preventDefault();
    heading.current?.focus();
  }

  function changeOpen(next: boolean) {
    if (saving) return;
    setProblem("");
    setOpen(next);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving) return;
    setSaving(true);
    setProblem("");
    try {
      await onSave(new FormData(event.currentTarget));
      setOpen(false);
    } catch (error) {
      setProblem(householdErrorMessage(error));
    } finally {
      setSaving(false);
    }
  }

  const form = (
    <form onSubmit={submit} className={cn("household-editor-form grid min-h-0 gap-6", !wide && "touch-pan-y overflow-y-auto overscroll-contain px-5 pb-5")} data-vaul-no-drag>
      {children}
      {problem && <FormProblem message={problem} />}
      <div className="household-actions grid grid-cols-2 gap-3 border-t border-border pt-5 sm:flex sm:justify-end">
        <Button type="button" variant="outline" className={cn(outlineActionClass, "min-h-12")} onClick={() => changeOpen(false)} disabled={saving}>Cancel</Button>
        <Button type="submit" variant={danger ? "destructive" : "default"} className={cn(primaryActionClass, danger && dangerSolidClass)} disabled={saving}>{saving ? "Working…" : saveLabel}</Button>
      </div>
    </form>
  );

  const titleClass = "font-heading text-[1.625rem] font-semibold leading-tight tracking-[-0.02em] text-foreground outline-none";
  const descriptionClass = "text-base leading-relaxed text-muted-foreground";

  if (wide) return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent className="household-editor household-dialog max-h-[90dvh] gap-6 overflow-y-auto overscroll-contain rounded-3xl border border-border bg-card p-7 text-base ring-0 shadow-[0_30px_80px_-30px_rgb(20_32_25/0.45)] sm:max-w-xl" showCloseButton={false} onOpenAutoFocus={autofocus}>
        <DialogHeader className="gap-2 pr-4"><DialogTitle ref={heading} tabIndex={focusHeading ? -1 : undefined} className={titleClass}>{title}</DialogTitle><DialogDescription className={descriptionClass}>{description}</DialogDescription></DialogHeader>
        {form}
      </DialogContent>
    </Dialog>
  );

  return (
    <Drawer open={open} onOpenChange={changeOpen} autoFocus dismissible={!saving}>
      <DrawerTrigger asChild>{trigger}</DrawerTrigger>
      <DrawerContent className="household-editor household-drawer max-h-[92dvh]! overflow-hidden rounded-t-3xl! border-border bg-card pb-[env(safe-area-inset-bottom,0px)] text-base" onOpenAutoFocus={autofocus}>
        <DrawerHeader className="shrink-0 gap-1.5 px-5 pt-4 pb-4 text-left"><DrawerTitle ref={heading} tabIndex={focusHeading ? -1 : undefined} className={titleClass}>{title}</DrawerTitle><DrawerDescription className={descriptionClass}>{description}</DrawerDescription></DrawerHeader>
        {form}
      </DrawerContent>
    </Drawer>
  );
}

export function ShareCode({ access, title, children }: { access: AccessCode; title: string; children: ReactNode }) {
  const [status, setStatus] = useState("");

  async function copy() {
    try {
      await navigator.clipboard.writeText(access.code);
      setStatus("Code copied.");
    } catch {
      setStatus("Select the code to copy it.");
    }
  }

  return (
    <section className="household-code grid gap-3 rounded-2xl border-2 border-dashed border-primary/30 bg-garden-soft/60 p-5" aria-label={title}>
      <h3 className="font-heading text-xl font-semibold">{title}</h3>
      <p className="max-w-[60ch]">{children}</p>
      <div className="flex flex-wrap items-center gap-3">
        <code className="min-w-0 rounded-xl border border-border bg-card px-4 py-2.5 font-mono text-[1.375rem] font-bold tracking-[0.12em] text-foreground select-all [overflow-wrap:anywhere]">{access.code}</code>
        <Button type="button" variant="outline" className={outlineActionClass} onClick={copy}><Copy data-icon="inline-start" aria-hidden="true" /> Copy code</Button>
      </div>
      {access.expires_at && <p className="text-[0.9375rem] text-muted-foreground">Expires {householdDate(access.expires_at)}.</p>}
      <p className="sr-only" role="status">{status}</p>
    </section>
  );
}

export function fieldText(fields: FormData, name: string) {
  return String(fields.get(name) ?? "").trim();
}
