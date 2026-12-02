import { useEffect, useState } from "react";
import { Alert, Linking } from "react-native";
import { Image } from "expo-image";
import { router } from "expo-router";

import { Action, Body, Card, Heading, Notice, Screen } from "@/components/ui";
import { api, familyImage, messageFor, webOrigin } from "@/lib/api";
import { useDeviceSession } from "@/lib/device-session";

export default function People() {
  const { device, unpair } = useDeviceSession();
  const [companionNumber, setNumber] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const token = device?.token;

  useEffect(() => {
    if (!token) return;
    const controller = new AbortController();
    void api.phone(token, controller.signal).then((settings) => {
      if (!controller.signal.aborted) setNumber(settings.configured ? settings.companion_number : null);
    }, () => { if (!controller.signal.aborted) setNumber(null); });
    return () => controller.abort();
  }, [token]);

  if (!device || !token) return null;
  const { household } = device;

  async function call(number: string) {
    if (!/^\+[1-9][0-9]{1,14}$/.test(number)) return;
    try { await Linking.openURL("tel:" + number); }
    catch { setProblem("This device couldn’t open the phone dialer."); }
  }

  return <Screen>
    {!!problem && <Notice error>{problem}</Notice>}
    <Heading>Family</Heading>
    {!household.family.length && <Body subtle>Shared family details will appear here.</Body>}
    {household.family.map((person) => {
      const photo = person.photo_url && familyImage(person.photo_url, token);
      return <Card key={person.id}>
        {photo && <Image source={photo} cachePolicy="none" contentFit="cover"
          style={{ width: "100%", aspectRatio: 1.5, borderRadius: 16 }}
          accessibilityLabel={person.caption || person.name} />}
        <Heading>{person.name}</Heading>
        <Body>{person.relationship}</Body>
        {!!person.caption && <Body subtle>{person.caption}</Body>}
      </Card>;
    })}
    <Heading>Trusted contacts</Heading>
    {!household.contacts.length && <Body subtle>Your household can add people to call.</Body>}
    {household.contacts.map((contact) => <Card key={contact.id}>
      <Heading>{contact.name}</Heading>
      <Body>{contact.relationship}</Body>
      <Action title={"Call " + contact.name} secondary onPress={() => void call(contact.phone)} />
    </Card>)}
    {companionNumber && <Card tint>
      <Heading>Call Daylily</Heading>
      <Body>Use your linked phone and have your companion PIN ready.</Body>
      <Action title="Open phone dialer" onPress={() => void call(companionNumber)} />
    </Card>}
    <Card>
      <Heading>Device settings</Heading>
      <Action title="Open household website" secondary onPress={() => void Linking.openURL(webOrigin + "/household").catch(() => setProblem("Couldn’t open the household website."))} />
      <Action title="Unpair this device" secondary onPress={() => Alert.alert(
        "Unpair this device?", "You’ll need a new code from your household to reconnect.",
        [{ text: "Cancel", style: "cancel" }, { text: "Unpair", style: "destructive", onPress: () => {
          void unpair().then(() => { if (router.canGoBack()) router.dismissAll(); }, (error) => setProblem(messageFor(error)));
        } }],
      )} />
    </Card>
  </Screen>;
}
