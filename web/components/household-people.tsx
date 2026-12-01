"use client";

import { ImagePlus, Plus, UserRound } from "lucide-react";
import Image from "next/image";
import { useId, useState } from "react";
import { fieldText, HouseholdEditor, TextField } from "@/components/household-shared";
import { Button } from "@/components/ui/button";
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field";
import { HouseholdError, householdApi, photoMaxBytes, photoTypes, type FamilyMember } from "@/lib/household-api";

function FamilyFields({ member }: { member?: FamilyMember }) {
  return (
    <FieldGroup className="household-fields">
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
    <FieldGroup className="household-fields">
      <TextField label="Photo" name="photo" type="file" accept={photoTypes.join(",")} description="Choose a JPEG, PNG, or WebP up to 5 MB." required />
      <Field className="household-check" orientation="horizontal">
        <input type="checkbox" id={agreementId} name="approved" required />
        <FieldLabel htmlFor={agreementId}>I have permission to share this photo with the household.</FieldLabel>
      </Field>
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

function PrivatePhoto({ src, caption }: { src: string; caption: string }) {
  const [unavailable, setUnavailable] = useState(false);

  return (
    <figure className="household-photo">
      {unavailable ? <p>Photo unavailable</p> : <Image
        src={src}
        width={720}
        height={480}
        alt=""
        unoptimized
        onError={() => setUnavailable(true)}
      />}
      <figcaption>{caption}</figcaption>
    </figure>
  );
}

export function HouseholdPeople({ family, upsert, remove }: {
  family: FamilyMember[];
  upsert: (member: FamilyMember, message: string) => void;
  remove: (id: string, message: string) => void;
}) {
  return (
    <section className="household-card household-section" aria-labelledby="family-title">
      <div className="household-section-head">
        <div><h2 id="family-title"><UserRound aria-hidden="true" /> Family details</h2><p>Add the people Daylily can talk about.</p></div>
        <HouseholdEditor
          trigger={<Button variant="outline"><Plus data-icon="inline-start" aria-hidden="true" /> Add person</Button>}
          title="Add a family member"
          description="Use a name and relationship the person knows."
          saveLabel="Add person"
          onSave={async (fields) => upsert(await householdApi.addFamily(getFamilyFields(fields)), "Family member added.")}
        ><FamilyFields /></HouseholdEditor>
      </div>

      {family.length === 0 ? <p className="household-empty">You can start a conversation now and add family details another time.</p> : <ul className="household-list family-list">
        {family.map((member) => <li key={member.id} className="family-person">
          <div><h3>{member.name}</h3><p>{member.relationship}</p></div>
          {member.photo_url ? <PrivatePhoto key={member.photo_url} src={member.photo_url} caption={member.caption} /> : member.caption && <p className="household-subtext">Caption saved. You can add an approved photo.</p>}
          {!member.caption && <p className="household-subtext">Add a caption in Edit details before uploading a photo.</p>}

          <div className="household-actions">
            <HouseholdEditor
              trigger={<Button variant="outline" aria-label={`Edit details for ${member.name}`}>Edit details</Button>}
              title={`Edit ${member.name}’s details`}
              description="Update their name, relationship, or caption."
              onSave={async (fields) => upsert(await householdApi.saveFamily(member.id, getFamilyFields(fields)), "Family details saved.")}
            ><FamilyFields member={member} /></HouseholdEditor>

            {member.caption && <HouseholdEditor
              trigger={<Button variant="outline" aria-label={`${member.photo_url ? "Replace" : "Add"} photo for ${member.name}`}><ImagePlus data-icon="inline-start" aria-hidden="true" /> {member.photo_url ? "Replace photo" : "Add photo"}</Button>}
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

            {member.photo_url && <HouseholdEditor
              trigger={<Button variant="ghost" aria-label={`Remove photo of ${member.name}`}>Remove photo</Button>}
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
              trigger={<Button variant="ghost" aria-label={`Remove ${member.name} from family details`}>Remove person</Button>}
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
        </li>)}
      </ul>}
    </section>
  );
}
