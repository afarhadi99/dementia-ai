"use client";

import { KeyRound, Laptop, UserRoundPlus } from "lucide-react";
import { useState } from "react";
import { fieldText, HouseholdEditor, ShareCode, TextField } from "@/components/household-shared";
import { Button } from "@/components/ui/button";
import { householdApi, householdDate, type AccessCode, type HouseholdState } from "@/lib/household-api";

type Update = (change: (state: HouseholdState) => HouseholdState, notice: string) => void;

function Devices({ devices, update, refresh }: { devices: HouseholdState["devices"]; update: Update; refresh: (announce?: boolean) => void }) {
  const [code, setCode] = useState<AccessCode | null>(null);

  return (
    <section className="household-card household-section" aria-labelledby="devices-title">
      <div className="household-section-head">
        <div><h2 id="devices-title"><Laptop aria-hidden="true" /> Paired devices</h2><p>Give another browser access to the companion.</p></div>
        <HouseholdEditor
          trigger={<Button variant="outline">Pair a device</Button>}
          title="Pair a device"
          description="Name the device so you can recognize it when you manage access."
          saveLabel="Create pairing code"
          onSave={async (fields) => {
            setCode(await householdApi.pairDevice(fieldText(fields, "label")));
            update((current) => current, "Pairing code ready.");
          }}
        ><TextField label="Device name" name="label" placeholder="Living room tablet" required maxLength={80} /></HouseholdEditor>
      </div>

      {code && <ShareCode key={code.code} title="One-time pairing code" access={code}>On the device you want to pair, open Daylily and choose Pair this device. Enter this code there.</ShareCode>}

      {devices.length === 0 ? <p className="household-empty">No devices paired yet.</p> : <ul className="household-list access-list">
        {devices.map((device) => <li key={device.id}>
          <div><h3>{device.label}</h3><p>Paired {householdDate(device.created_at)}</p></div>
          <HouseholdEditor
            trigger={<Button variant="ghost" aria-label={`Revoke access for ${device.label}`}>Revoke access</Button>}
            title={`Revoke ${device.label}?`}
            description="This device will lose access to the household’s companion. It can be paired again with a new code."
            saveLabel="Revoke access"
            danger
            onSave={async () => {
              await householdApi.revokeDevice(device.id);
              update((current) => ({ ...current, devices: current.devices.filter((item) => item.id !== device.id) }), "Device access revoked.");
            }}
          />
        </li>)}
      </ul>}

      {code && <div className="household-actions"><Button variant="outline" onClick={() => refresh(true)}>Refresh devices</Button></div>}
    </section>
  );
}

function Caregivers({ state, update, refresh }: { state: HouseholdState; update: Update; refresh: () => void }) {
  const [code, setCode] = useState<AccessCode | null>(null);

  return (
    <section className="household-card household-section" aria-labelledby="caregivers-title">
      <div className="household-section-head">
        <div><h2 id="caregivers-title"><UserRoundPlus aria-hidden="true" /> Caregivers</h2><p>Invite someone you trust to help manage this household.</p></div>
        <HouseholdEditor
          trigger={<Button variant="outline">Invite caregiver</Button>}
          title="Invite a caregiver"
          description="Caregivers can see and edit the household’s profile, family photos and medication schedules, check reminder responses, and manage paired devices. Share the code directly with the person you’re inviting."
          saveLabel="Create invitation"
          onSave={async () => {
            const access = await householdApi.invite();
            setCode(access);
            const { id, expires_at } = access;
            update((current) => id && expires_at ? { ...current, invitations: [...current.invitations, { id, expires_at }] } : current, "Invitation code ready.");
          }}
        />
      </div>

      {code && <ShareCode key={code.code} access={code} title="Caregiver invitation code">Ask your caregiver to choose Use a caregiver invitation from setup and enter this code once.</ShareCode>}
      {state.caregivers.length === 0 && state.invitations.length === 0 ? <p className="household-empty">No caregivers or pending invitations.</p> : <ul className="household-list access-list">
        {state.caregivers.map((caregiver) => <li key={caregiver.id}>
          <div><h3>{caregiver.email}</h3><p>Caregiver</p></div>
          <HouseholdEditor
            trigger={<Button variant="ghost" aria-label={`Remove caregiver ${caregiver.email}`}>Remove access</Button>}
            title="Remove caregiver access?"
            description={`${caregiver.email} and the devices they paired will lose access to this household.`}
            saveLabel="Remove access"
            danger
            onSave={async () => {
              await householdApi.revokeCaregiver(caregiver.id);
              update((current) => ({ ...current, caregivers: current.caregivers.filter((item) => item.id !== caregiver.id) }), "Caregiver access removed.");
              refresh();
            }}
          />
        </li>)}
        {state.invitations.map((invite) => <li key={invite.id}>
          <div><h3>Pending invitation</h3><p>Expires {householdDate(invite.expires_at)}</p></div>
          <HouseholdEditor
            trigger={<Button variant="ghost">Cancel invitation</Button>}
            title="Cancel this invitation?"
            description="The person you invited will no longer be able to join using this code."
            saveLabel="Cancel invitation"
            danger
            onSave={async () => {
              await householdApi.revokeInvite(invite.id);
              if (code?.id === invite.id) setCode(null);
              update((current) => ({ ...current, invitations: current.invitations.filter((item) => item.id !== invite.id) }), "Invitation canceled.");
            }}
          />
        </li>)}
      </ul>}
    </section>
  );
}

function Recovery({ update }: { update: Update }) {
  const [code, setCode] = useState<AccessCode | null>(null);

  return (
    <section className="household-card household-section" aria-labelledby="recovery-title">
      <div className="household-section-head">
        <div><h2 id="recovery-title"><KeyRound aria-hidden="true" /> Account recovery</h2><p>Save a recovery code so you can reset your password.</p></div>
        <HouseholdEditor
          trigger={<Button variant="outline">Create recovery code</Button>}
          title="Create a recovery code?"
          description="This replaces any recovery code you already saved. Keep the new code somewhere private."
          saveLabel="Create recovery code"
          onSave={async () => {
            setCode(await householdApi.createRecoveryCode());
            update((current) => current, "Recovery code ready.");
          }}
        />
      </div>

      {code && <>
        <ShareCode key={code.code} access={code} title="Your recovery code">Save this code now. You can use it once with your email to reset your password.</ShareCode>
        <div className="household-actions"><Button variant="outline" onClick={() => setCode(null)}>Hide recovery code</Button></div>
      </>}
    </section>
  );
}

export function HouseholdAccess({ state, update, refresh }: { state: HouseholdState; update: Update; refresh: (announce?: boolean) => void }) {
  return <>
    <Devices devices={state.devices} update={update} refresh={refresh} />
    {state.role === "owner" && <Caregivers state={state} update={update} refresh={refresh} />}
    <Recovery update={update} />
  </>;
}
