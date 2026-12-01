"use client";

import { ImagePlus, Pencil, Plus, UsersRound } from "lucide-react";
import Image from "next/image";
import { useId, useState, type ReactNode } from "react";
import { CheckRow, fieldText, HouseholdEditor, TextField } from "@/components/household-shared";
import { dangerQuietActionClass, EmptyNote, outlineActionClass, Panel, PanelHeader, primaryActionClass } from "@/components/household/ui";
import { Button } from "@/components/ui/button";
import { FieldGroup } from "@/components/ui/field";
import { HouseholdError, householdApi, photoMaxBytes, photoTypes, type FamilyMember } from "@/lib/household-api";
import { cn } from "@/lib/utils";

function FamilyFields({ member }: { member?: FamilyMember }) {
  return (
    <FieldGroup className="household-fields gap-5">
      <TextField label="Name" name="name" defaultValue={member?.name} required maxLength={80} />
      <TextField label="Relationship" name="relationship" defaultValue={member?.relationship} required maxLength={80} />
      <TextField
        label={member?.photo_url ? "Photo caption" : "Photo caption (optional)"}
        name="caption"
        description="Describe who is in the photo and what is happening. A caption is required before sharing a photo."
        defaultValue={member?.caption}
        required={Boolean(member?.photo_url)}
        maxLength={300}
      />
    </FieldGroup>
  );
}

function PhotoFields() {
  const agreementId = useId();
  return (
    <FieldGroup className="household-fields gap-5">
      <TextField label="Photo" name="photo" type="file" accept={photoTypes.join(",")} description="Choose a JPEG, PNG, or WebP up to 5 MB." required />
      <CheckRow id={agreementId} name="approved" required label="I have permission to share this photo with the household." />
    </FieldGroup>
  );
}

function getFamilyFields(fields: FormData) {
  return {
    name: fieldText(fields, "name"),
    relationship: fieldText(fields, "relationship"),
    caption: fieldText(fields, "caption"),
  };
}

const frameClass = "aspect-[4/3] w-full overflow-hidden rounded-xl bg-paper-deep";

function PrivatePhoto({ src, caption, children }: { src: string; caption: string; children: ReactNode }) {
  const [unavailable, setUnavailable] = useState(false);

  return (
    <figure className="household-photo m-0 grid gap-3">
      {unavailable ? <p className={`${frameClass} grid place-content-center text-muted-foreground`}>Photo unavailable</p> : <Image
        src={src}
        width={720}
        height={480}
        alt=""
        unoptimized
        className={`${frameClass} h-auto object-cover`}
        onError={() => setUnavailable(true)}
      />}
      {children}
      <figcaption className="px-1 font-heading text-[1.0625rem] italic leading-snug text-foreground/85">{caption}</figcaption>
    </figure>
  );
}

function Initials({ name }: { name: string }) {
  const letters = name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase() ?? "").join("");
  return (
    <div aria-hidden="true" className={cn(frameClass, "relative grid aspect-[5/2] place-items-center bg-[radial-gradient(circle_at_30%_20%,var(--bloom-soft),transparent_65%)] sm:aspect-[4/3]")}>
      <span className="font-display-soft text-5xl font-medium text-primary/80">{letters || "?"}</span>
    </div>
  );
}

function MemberName({ member }: { member: FamilyMember }) {
  return (
    <div className="grid gap-0.5 px-1">
      <h3 className="font-heading text-[1.375rem] font-semibold leading-tight">{member.name}</h3>
      <p className="font-semibold text-muted-foreground">{member.relationship}</p>
    </div>
  );
}

export function HouseholdPeople({ family, upsert, remove }: {
  family: FamilyMember[];
  upsert: (member: FamilyMember, message: string) => void;
  remove: (id: string, message: string) => void;
}) {
  return (
    <Panel className="grid gap-6" aria-labelledby="family-title">
      <PanelHeader
        id="family-title"
        icon={UsersRound}
        title="Family details"
        description="Add the people Daylily can talk about. A captioned photo helps the companion talk about them warmly."
        actions={<HouseholdEditor
          trigger={<Button className={primaryActionClass}><Plus data-icon="inline-start" aria-hidden="true" /> Add person</Button>}
          title="Add a family member"
          description="Use a name and relationship the person knows."
          saveLabel="Add person"
          onSave={async (fields) => upsert(await householdApi.addFamily(getFamilyFields(fields)), "Family member added.")}
        ><FamilyFields /></HouseholdEditor>}
      />

      {family.length === 0 ? <EmptyNote>You can start a conversation now and add family details another time.</EmptyNote> : <ul className="household-list family-list grid gap-5 sm:grid-cols-2 2xl:grid-cols-3">
        {family.map((member) => <li key={member.id} className="family-person flex min-w-0 flex-col gap-4 rounded-2xl border border-border bg-background/60 p-3.5 pb-4 shadow-[0_14px_30px_-24px_rgb(23_35_28/0.5)]">
          {member.photo_url ? <PrivatePhoto key={member.photo_url} src={member.photo_url} caption={member.caption}>
            <MemberName member={member} />
            {!member.caption && <p className="household-subtext px-1 text-[0.9375rem] text-muted-foreground">Add a caption in Edit details before uploading a photo.</p>}
          </PrivatePhoto> : <div className="grid gap-3">
            <Initials name={member.name} />
            <MemberName member={member} />
            {member.caption && <p className="px-1 font-heading text-[1.0625rem] italic leading-snug text-foreground/85">{member.caption}</p>}
            <p className="household-subtext px-1 text-[0.9375rem] text-muted-foreground">{member.caption ? "Caption saved. You can add an approved photo." : "Add a caption in Edit details before uploading a photo."}</p>
          </div>}

          <div className="household-actions mt-auto grid gap-2 px-1">
            <div className="flex flex-wrap gap-2">
              <HouseholdEditor
                trigger={<Button variant="outline" className={outlineActionClass} aria-label={`Edit details for ${member.name}`}><Pencil data-icon="inline-start" aria-hidden="true" /> Edit details</Button>}
                title={`Edit ${member.name}’s details`}
                description="Update their name, relationship, or caption."
                onSave={async (fields) => upsert(await householdApi.saveFamily(member.id, getFamilyFields(fields)), "Family details saved.")}
              ><FamilyFields member={member} /></HouseholdEditor>

              {member.caption && <HouseholdEditor
                trigger={<Button variant="outline" className={outlineActionClass} aria-label={`${member.photo_url ? "Replace" : "Add"} photo for ${member.name}`}><ImagePlus data-icon="inline-start" aria-hidden="true" /> {member.photo_url ? "Replace photo" : "Add photo"}</Button>}
                title={member.photo_url ? "Replace approved photo" : "Add an approved photo"}
                description="This photo will be private to the household and shared with paired devices when profile sharing is on."
                saveLabel="Upload photo"
                onSave={async (fields) => {
                  const file = fields.get("photo");
                  if (!(file instanceof File) || !file.size || !photoTypes.includes(file.type) || file.size > photoMaxBytes) {
                    throw new HouseholdError(422, "Choose a JPEG, PNG, or WebP photo up to 5 MB.");
                  }
                  const saved = await householdApi.savePhoto(member.id, file);
                  upsert(saved, "Photo saved.");
                }}
              ><PhotoFields /></HouseholdEditor>}
            </div>

            <div className="flex flex-wrap gap-x-1 border-t border-border pt-2">
              {member.photo_url && <HouseholdEditor
                trigger={<Button variant="ghost" className={dangerQuietActionClass} aria-label={`Remove photo of ${member.name}`}>Remove photo</Button>}
                title="Remove this photo?"
                description="The photo will be removed from this household. The family details and caption will stay."
                saveLabel="Remove photo"
                danger
                onSave={async () => {
                  await householdApi.removePhoto(member.id);
                  upsert({ ...member, photo_url: null }, "Photo removed.");
                }}
              />}
              <HouseholdEditor
                trigger={<Button variant="ghost" className={dangerQuietActionClass} aria-label={`Remove ${member.name} from family details`}>Remove person</Button>}
                title={`Remove ${member.name}?`}
                description="This removes their family details, caption, and any photo from the household."
                saveLabel="Remove person"
                danger
                onSave={async () => {
                  await householdApi.removeFamily(member.id);
                  remove(member.id, "Family member removed.");
                }}
              />
            </div>
          </div>
        </li>)}
      </ul>}
    </Panel>
  );
}
