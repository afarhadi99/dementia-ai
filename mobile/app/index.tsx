import { useState } from "react";
import { ActivityIndicator, Linking } from "react-native";
import { Image } from "expo-image";

import { Companion } from "@/components/companion";
import { Action, Body, Card, Field, Heading, Notice, palette, Screen, Title } from "@/components/ui";
import { messageFor, webOrigin } from "@/lib/api";
import { useDeviceSession } from "@/lib/device-session";

const portrait = require("../assets/daylily-family-album.webp");

export default function Home() {
  const { device, loading, problem, pair, unpair, refresh } = useDeviceSession();
  const [code, setCode] = useState("");
  const [saving, setSaving] = useState(false);
  const [formProblem, setFormProblem] = useState("");

  async function connect() {
    setSaving(true);
    setFormProblem("");
    try { await pair(code.trim()); setCode(""); }
    catch (error) { setFormProblem(messageFor(error)); }
    finally { setSaving(false); }
  }

  if (loading) return <Screen><ActivityIndicator color={palette.strong} /><Body>Opening Daylily…</Body></Screen>;
  if (device?.household.consent) {
    const { token, household } = device;
    const version = JSON.stringify([household.household_id, household.profile, household.family, household.contacts, household.memory?.revision]);
    return <Companion key={version} token={token} household={household} refresh={refresh} />;
  }
  return <Screen>
    <Image source={portrait} contentFit="cover" style={{ height: 212, width: "100%", borderRadius: 24 }}
      accessibilityLabel="An older woman and her granddaughter look through a family album" />
    <Title>{device ? "You’re paired" : "Welcome to Daylily"}</Title>
    {device ? <Card>
      <Heading>Sharing is paused</Heading>
      <Body>Your household can turn profile sharing on to make your companion available here.</Body>
      <Action title="Check sharing again" onPress={() => void refresh()} />
      <Action title="Unpair this device" secondary onPress={() => void unpair().catch((error) => setFormProblem(messageFor(error)))} />
    </Card> : <Card>
      <Heading>Pair this device</Heading>
      <Body>Ask your household to open Devices in Daylily and create a pairing code.</Body>
      <Field label="Pairing code" value={code} onChangeText={setCode} autoCapitalize="characters" autoCorrect={false} maxLength={32} />
      <Action title={saving ? "Pairing…" : "Pair device"} disabled={saving || !code.trim()} onPress={() => void connect()} />
      <Action title="Open household settings" secondary onPress={() => void Linking.openURL(webOrigin + "/household").catch(() => setFormProblem("Couldn’t open household settings."))} />
      {problem && <Action title="Retry connection" secondary onPress={() => void refresh()} />}
    </Card>}
    {!!(formProblem || problem) && <Notice error>{formProblem || problem}</Notice>}
    <Body subtle>Prototype for sample information.</Body>
  </Screen>;
}
