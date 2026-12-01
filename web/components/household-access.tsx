"use client";

import { Clock, KeyRound, Laptop, MonitorSmartphone, RefreshCw, UserRound, UserRoundPlus } from "lucide-react";
import { useState, type ReactNode } from "react";
import { fieldText, HouseholdEditor, ShareCode, TextField } from "@/components/household-shared";
import { dangerQuietActionClass, EmptyNote, ListRow, outlineActionClass, Panel, PanelHeader } from "@/components/household/ui";
import { Button } from "@/components/ui/button";
import { householdApi, householdDate, type AccessCode, type HouseholdState } from "@/lib/household-api";

type Update = (change: (state: HouseholdState) => HouseholdState, notice: string) => void;

function RowLabel({ icon: Icon, title, detail }: { icon: typeof Laptop; title: ReactNode; detail: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-[1_1_14rem] items-center gap-3.5">
      <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-muted text-primary"><Icon aria-hidden="true" strokeWidth={1.75} className="size-5" /></span>
      <div className="min-w-0">
        <h3 className="text-lg font-bold leading-snug [overflow-wrap:anywhere]">{title}</h3>
        <p className="text-[0.9375rem] text-muted-foreground">{detail}</p>
      </div>
    </div>
  );
}

function Devices({ devices, update, refresh }: { devices: HouseholdState["devices"]; update: Update; refresh: (announce?: boolean) => void }) {
  const [code, setCode] = useState<AccessCode | null>(null);

  return (
    <Panel className="grid gap-6" aria-labelledby="devices-title">
      <PanelHeader
        id="devices-title"
        icon={Laptop}
        title="Paired devices"
        description="Give another browser, such as a tablet at home, access to the companion."
        actions={<HouseholdEditor
          trigger={<Button variant="outline" className={outlineActionClass}>Pair a device</Button>}
          title="Pair a device"
          description="Name the device so you can recognize it when you manage access."
          saveLabel="Create pairing code"
          onSave={async (fields) => {
            setCode(await householdApi.pairDevice(fieldText(fields, "label")));
            update((current) => current, "Pairing code ready.");
          }}
        ><TextField label="Device name" name="label" placeholder="Living room tablet" required maxLength={80} /></HouseholdEditor>}
      />

      {code && <ShareCode key={code.code} title="One-time pairing code" access={code}>On the device you want to pair, open Daylily and choose Pair this device. Enter this code there.</ShareCode>}

      {devices.length === 0 ? <EmptyNote>No devices paired yet.</EmptyNote> : <ul className="household-list access-list grid">
        {devices.map((device) => <ListRow key={device.id}>
          <RowLabel icon={MonitorSmartphone} title={device.label} detail={`Paired ${householdDate(device.created_at)}`} />
          <HouseholdEditor
            trigger={<Button variant="ghost" className={dangerQuietActionClass} aria-label={`Revoke access for ${device.label}`}>Revoke access</Button>}
            title={`Revoke ${device.label}?`}
            description="This device will lose access to the household’s companion. It can be paired again with a new code."
            saveLabel="Revoke access"
            danger
            onSave={async () => {
              await householdApi.revokeDevice(device.id);
              update((current) => ({ ...current, devices: current.devices.filter((item) => item.id !== device.id) }), "Device access revoked.");
            }}
          />
        </ListRow>)}
      </ul>}

      {code && <div><Button variant="outline" className={outlineActionClass} onClick={() => refresh(true)}><RefreshCw data-icon="inline-start" aria-hidden="true" /> Refresh devices</Button></div>}
    </Panel>
  );
}

function Caregivers({ state, update, refresh }: { state: HouseholdState; update: Update; refresh: () => void }) {
  const [code, setCode] = useState<AccessCode | null>(null);

  return (
    <Panel className="grid gap-6" aria-labelledby="caregivers-title">
      <PanelHeader
        id="caregivers-title"
        icon={UserRoundPlus}
        title="Caregivers"
        description="Invite someone you trust to help manage this household."
        actions={<HouseholdEditor
          trigger={<Button variant="outline" className={outlineActionClass}>Invite caregiver</Button>}
          title="Invite a caregiver"
          description="Caregivers can see and edit the household’s profile, family photos and medication schedules, check reminder responses, and manage paired devices. Share the code directly with the person you’re inviting."
          saveLabel="Create invitation"
          onSave={async () => {
            const access = await householdApi.invite();
            setCode(access);
            const { id, expires_at } = access;
            update((current) => id && expires_at ? { ...current, invitations: [...current.invitations, { id, expires_at }] } : current, "Invitation code ready.");
          }}
        />}
      />

      {code && <ShareCode key={code.code} access={code} title="Caregiver invitation code">Ask your caregiver to choose Use a caregiver invitation from setup and enter this code once.</ShareCode>}
      {state.caregivers.length === 0 && state.invitations.length === 0 ? <EmptyNote>No caregivers or pending invitations.</EmptyNote> : <ul className="household-list access-list grid">
        {state.caregivers.map((caregiver) => <ListRow key={caregiver.id}>
          <RowLabel icon={UserRound} title={caregiver.email} detail="Caregiver" />
          <HouseholdEditor
            trigger={<Button variant="ghost" className={dangerQuietActionClass} aria-label={`Remove caregiver ${caregiver.email}`}>Remove access</Button>}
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
        </ListRow>)}
        {state.invitations.map((invite) => <ListRow key={invite.id}>
          <RowLabel icon={Clock} title="Pending invitation" detail={`Expires ${householdDate(invite.expires_at)}`} />
          <HouseholdEditor
            trigger={<Button variant="ghost" className={dangerQuietActionClass}>Cancel invitation</Button>}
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
        </ListRow>)}
      </ul>}
    </Panel>
  );
}

function Recovery({ update }: { update: Update }) {
  const [code, setCode] = useState<AccessCode | null>(null);

  return (
    <Panel tone="paper" className="grid gap-6" aria-labelledby="recovery-title">
      <PanelHeader
        id="recovery-title"
        icon={KeyRound}
        title="Account recovery"
        description="Save a recovery code so you can reset your password."
        actions={<HouseholdEditor
          trigger={<Button variant="outline" className={outlineActionClass}>Create recovery code</Button>}
          title="Create a recovery code?"
          description="This replaces any recovery code you already saved. Keep the new code somewhere private."
          saveLabel="Create recovery code"
          onSave={async () => {
            setCode(await householdApi.createRecoveryCode());
            update((current) => current, "Recovery code ready.");
          }}
        />}
      />

      {code && <>
        <ShareCode key={code.code} access={code} title="Your recovery code">Save this code now. You can use it once with your email to reset your password.</ShareCode>
        <div><Button variant="outline" className={outlineActionClass} onClick={() => setCode(null)}>Hide recovery code</Button></div>
      </>}
    </Panel>
  );
}

export function HouseholdAccess({ state, update, refresh }: { state: HouseholdState; update: Update; refresh: (announce?: boolean) => void }) {
  return <>
    <Devices devices={state.devices} update={update} refresh={refresh} />
    {state.role === "owner" && <Caregivers state={state} update={update} refresh={refresh} />}
    <Recovery update={update} />
  </>;
}
