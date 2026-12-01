"use client";

import { Info, Pencil, PhoneCall, Plus } from "lucide-react";
import { useId } from "react";
import { fieldText, HouseholdEditor, TextField } from "@/components/household-shared";
import { Callout, dangerQuietActionClass, EmptyNote, outlineActionClass, Panel, PanelHeader, primaryActionClass } from "@/components/household/ui";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { formatPhone, HouseholdError, householdApi, type HouseholdState, type TrustedContact } from "@/lib/household-api";

/** The household can approve at most this many people for the companion's "call someone" action. */
export const contactLimit = 5;

const phoneHelp = "Include the area code. Numbers outside the US need their country code, like +44.";

function ContactFields({ contact }: { contact?: TrustedContact }) {
  return (
    <FieldGroup className="household-fields gap-5">
      <TextField label="Name" name="name" defaultValue={contact?.name} required maxLength={80} autoComplete="off" />
      <TextField label="Relationship" name="relationship" description="For example, Daughter or Neighbor." defaultValue={contact?.relationship} required maxLength={80} autoComplete="off" />
      <TextField label="Phone number" name="phone" type="tel" autoComplete="tel" inputMode="tel" description={phoneHelp}
        defaultValue={contact ? formatPhone(contact.phone) : undefined} required maxLength={32} />
    </FieldGroup>
  );
}

function getContactFields(fields: FormData) {
  const contact = {
    name: fieldText(fields, "name"),
    relationship: fieldText(fields, "relationship"),
    phone: fieldText(fields, "phone"),
  };
  if (!contact.name || !contact.relationship) throw new HouseholdError(422, "Enter a name and relationship.");
  return contact;
}

/** Name and relationship are checked in the form, so the server's generic 422 almost always means the phone number. */
async function withPhoneHint<T>(save: Promise<T>) {
  try {
    return await save;
  } catch (error) {
    if (error instanceof HouseholdError && error.status === 422) {
      throw new HouseholdError(422, `Check the phone number. ${phoneHelp}`);
    }
    throw error;
  }
}

function Initials({ name }: { name: string }) {
  const letters = name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase() ?? "").join("");
  return (
    <span aria-hidden="true" className="grid size-12 shrink-0 place-items-center rounded-full bg-bloom-soft font-heading text-xl font-semibold text-accent-foreground">
      {letters || "?"}
    </span>
  );
}

export function HouseholdContacts({ contacts, preferredName, sharing, update }: {
  contacts: TrustedContact[];
  preferredName: string;
  sharing: boolean;
  update: (change: (current: HouseholdState) => HouseholdState, message: string) => void;
}) {
  const limitId = useId();
  const full = contacts.length >= contactLimit;

  function upsert(contact: TrustedContact, message: string) {
    update((current) => {
      const list = current.contacts ?? [];
      return {
        ...current,
        contacts: list.some(({ id }) => id === contact.id)
          ? list.map((item) => item.id === contact.id ? contact : item)
          : [...list, contact],
      };
    }, message);
  }

  function drop(id: string) {
    update((current) => ({ ...current, contacts: (current.contacts ?? []).filter((item) => item.id !== id) }), "Contact removed.");
  }

  const addButton = <Button className={primaryActionClass} disabled={full} aria-describedby={full ? limitId : undefined}>
    <Plus data-icon="inline-start" aria-hidden="true" /> Add contact
  </Button>;

  return (
    <Panel className="household-contacts grid gap-6" aria-labelledby="contacts-title">
      <PanelHeader
        id="contacts-title"
        icon={PhoneCall}
        title="Trusted contacts"
        description={`The people Daylily offers when ${preferredName} asks for help or wants to call someone. Daylily never calls anyone itself.`}
        actions={full ? addButton : <HouseholdEditor
          trigger={addButton}
          title="Add a trusted contact"
          description={`${preferredName} will see a button to call this person from the companion.`}
          saveLabel="Add contact"
          onSave={async (fields) => upsert(await withPhoneHint(householdApi.addContact(getContactFields(fields))), "Contact added.")}
        ><ContactFields /></HouseholdEditor>}
      />

      {full && <p id={limitId} className="household-subtext -mt-2 text-[0.9375rem] text-muted-foreground">
        You can keep up to {contactLimit} trusted contacts. Remove one to add someone else.
      </p>}

      {!sharing && <Callout icon={Info}>
        <p className="text-[0.9375rem]">Paired devices show contacts only while profile sharing is on.</p>
      </Callout>}

      {contacts.length === 0 ? <EmptyNote>
        No trusted contacts yet. Add someone {preferredName} would be glad to hear from, like a family member or close friend, so there is always a person to call.
      </EmptyNote> : <ul className="household-list contact-list grid gap-4 md:grid-cols-2">
        {contacts.map((contact) => <li key={contact.id} className="contact-person flex min-w-0 flex-col gap-4 rounded-2xl border border-border bg-background/60 p-4 shadow-[0_14px_30px_-24px_rgb(23_35_28/0.5)]">
          <div className="flex min-w-0 items-start gap-3.5">
            <Initials name={contact.name} />
            <div className="grid min-w-0 gap-0.5">
              <h3 className="font-heading text-[1.375rem] font-semibold leading-tight">{contact.name}</h3>
              <p className="font-semibold text-muted-foreground">{contact.relationship}</p>
              <a href={`tel:${contact.phone}`} aria-label={`${formatPhone(contact.phone)}, phone number for ${contact.name}`}
                className="mt-1 inline-flex min-h-11 w-fit items-center font-semibold text-primary underline decoration-primary/35 underline-offset-4 hover:decoration-primary [overflow-wrap:anywhere]">
                {formatPhone(contact.phone)}
              </a>
            </div>
          </div>

          <div className="household-actions mt-auto flex flex-wrap gap-x-1 gap-y-2 border-t border-border pt-3">
            <HouseholdEditor
              trigger={<Button variant="outline" className={outlineActionClass} aria-label={`Edit contact ${contact.name}`}><Pencil data-icon="inline-start" aria-hidden="true" /> Edit</Button>}
              title={`Edit ${contact.name}`}
              description="Update their name, relationship, or phone number."
              onSave={async (fields) => upsert(await withPhoneHint(householdApi.saveContact(contact.id, getContactFields(fields))), "Contact saved.")}
            ><ContactFields contact={contact} /></HouseholdEditor>
            <HouseholdEditor
              trigger={<Button variant="ghost" className={dangerQuietActionClass} aria-label={`Remove ${contact.name} from trusted contacts`}>Remove</Button>}
              title={`Remove ${contact.name}?`}
              description={`${preferredName} will no longer see a button to call ${contact.name} on the companion. You can add them again later.`}
              saveLabel="Remove contact"
              danger
              onSave={async () => {
                try {
                  await householdApi.removeContact(contact.id);
                } catch (error) {
                  // Already removed elsewhere: the goal is met, so just catch up.
                  if (!(error instanceof HouseholdError && error.status === 404)) throw error;
                }
                drop(contact.id);
              }}
            />
          </div>
        </li>)}
      </ul>}
    </Panel>
  );
}
