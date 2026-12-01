"use client";

import { Copy, Flower2, ShieldCheck, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useId, useRef, useState, useSyncExternalStore, type ComponentProps, type FormEvent, type ReactElement, type ReactNode } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Drawer, DrawerContent, DrawerDescription, DrawerHeader, DrawerTitle, DrawerTrigger } from "@/components/ui/drawer";
import { Field, FieldDescription, FieldGroup, FieldLabel } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { householdDate, householdErrorMessage, type AccessCode, type HouseholdProfile } from "@/lib/household-api";

export const consentTitle = "Share the profile with paired devices";
export const consentDescription = "Allow paired devices to show the preferred name, form of address, family details and approved photos, and let Daylily use these details in local conversation. Paired devices can also show and read any medication reminders the household approves. Turning sharing off pauses reminders on the companion.";

export function HouseholdFrame({ children, actions }: { children: ReactNode; actions?: ReactNode }) {
  return (
    <div className="household-area">
      <header className="site-header">
        <div className="page-width header-content">
          <Link href="/" className="brand"><span className="brand-mark"><Flower2 aria-hidden="true" /></span>Daylily</Link>
          {actions && <nav className="household-actions" aria-label="Account">{actions}</nav>}
        </div>
      </header>
      <main className="household-content" id="household-main">{children}</main>
      <footer className="household-footer"><ShieldCheck aria-hidden="true" /> Prototype. Use sample information only.</footer>
    </div>
  );
}

export function FormProblem({ message }: { message: string }) {
  return <Alert className="household-problem"><TriangleAlert aria-hidden="true" /><AlertDescription>{message}</AlertDescription></Alert>;
}

export function TextField({ label, description, ...props }: ComponentProps<typeof Input> & { label: string; description?: string }) {
  const id = useId();
  return (
    <Field data-invalid={props["aria-invalid"] ? true : undefined}>
      <FieldLabel htmlFor={id}>{label}</FieldLabel>
      <Input id={id} aria-describedby={description ? `${id}-description` : undefined} {...props} />
      {description && <FieldDescription id={`${id}-description`}>{description}</FieldDescription>}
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
  return <Field>
    <FieldLabel htmlFor={zoneId}>Time zone</FieldLabel>
    <select id={zoneId} name="timezone" required defaultValue={defaultValue ?? ""} aria-describedby={description ? `${zoneId}-hint` : undefined}>
      <option value="" disabled>Choose a time zone</option>
      {defaultValue && !timeZones.some(([key]) => key === defaultValue) && <option value={defaultValue}>{timeZoneLabel(defaultValue)}</option>}
      {timeZones.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select>
    {description && <FieldDescription id={`${zoneId}-hint`}>{description}</FieldDescription>}
  </Field>;
}

export function ProfileFields({ profile, assisted = false }: { profile?: HouseholdProfile; assisted?: boolean }) {
  return (
    <FieldGroup className="household-fields">
      <TextField label="Preferred name" name="preferred_name" maxLength={80} required defaultValue={profile?.preferred_name} />
      <TimeZoneField defaultValue={profile?.timezone} />
      <TextField label={assisted ? "How should Daylily address them? (optional)" : "How should Daylily address you? (optional)"} name="form_of_address" maxLength={80} defaultValue={profile?.form_of_address} description="Leave blank to use the preferred name." />
    </FieldGroup>
  );
}

export function ProfileConsent({ defaultChecked = false }: { defaultChecked?: boolean }) {
  const id = useId();
  return (
    <Field className="household-check" orientation="horizontal">
      <input id={id} type="checkbox" name="consent" defaultChecked={defaultChecked} aria-describedby={`${id}-description`} />
      <div>
        <FieldLabel htmlFor={id}>{consentTitle}</FieldLabel>
        <FieldDescription id={`${id}-description`}>{consentDescription}</FieldDescription>
      </div>
    </Field>
  );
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
    <form onSubmit={submit} className="household-editor-form" data-vaul-no-drag>
      {children}
      {problem && <FormProblem message={problem} />}
      <div className="household-actions">
        <Button type="button" variant="outline" onClick={() => changeOpen(false)} disabled={saving}>Cancel</Button>
        <Button type="submit" variant={danger ? "destructive" : "default"} disabled={saving}>{saving ? "Working…" : saveLabel}</Button>
      </div>
    </form>
  );

  if (wide) return (
    <Dialog open={open} onOpenChange={changeOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent className="household-editor household-dialog" showCloseButton={false} onOpenAutoFocus={autofocus}>
        <DialogHeader><DialogTitle ref={heading} tabIndex={focusHeading ? -1 : undefined}>{title}</DialogTitle><DialogDescription>{description}</DialogDescription></DialogHeader>
        {form}
      </DialogContent>
    </Dialog>
  );

  return (
    <Drawer open={open} onOpenChange={changeOpen} autoFocus dismissible={!saving}>
      <DrawerTrigger asChild>{trigger}</DrawerTrigger>
      <DrawerContent className="household-editor household-drawer" onOpenAutoFocus={autofocus}>
        <DrawerHeader><DrawerTitle ref={heading} tabIndex={focusHeading ? -1 : undefined}>{title}</DrawerTitle><DrawerDescription>{description}</DrawerDescription></DrawerHeader>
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
    <section className="household-code" aria-label={title}>
      <h3>{title}</h3>
      <p>{children}</p>
      <div className="household-actions">
        <code>{access.code}</code>
        <Button type="button" variant="outline" onClick={copy}><Copy data-icon="inline-start" aria-hidden="true" /> Copy code</Button>
      </div>
      {access.expires_at && <p>Expires {householdDate(access.expires_at)}.</p>}
      <p className="sr-only" role="status">{status}</p>
    </section>
  );
}

export function fieldText(fields: FormData, name: string) {
  return String(fields.get(name) ?? "").trim();
}
