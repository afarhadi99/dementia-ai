import { router } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import { File } from "expo-file-system";

import { ApiError, api, messageFor, type Conversation, type Household, type Reply } from "@/lib/api";
import { removeFile, useVoice } from "@/lib/use-voice";
import { Action, Body, Card, Field, Heading, Notice, Screen, styles, Title } from "./ui";
import { Today } from "./today";

export function Companion({ token, household, refresh }: {
  token: string; household: Household; refresh: () => Promise<void>;
}) {
  const voice = useVoice();
  const active = useRef<Conversation | null>(null);
  const pending = useRef<AbortController | null>(null);
  const [session, setSession] = useState<Conversation | null>(null);
  const [reply, setReply] = useState<Reply | null>(null);
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState("");
  const [typing, setTyping] = useState(false);
  const [problem, setProblem] = useState("");

  function end() {
    pending.current?.abort();
    pending.current = null;
    voice.cancel();
    if (active.current) void api.closeConversation(token, active.current.session_id).catch(() => {});
    active.current = null;
    setSession(null);
    setReply(null);
    setDraft("");
    setTyping(false);
    setBusy(false);
    setProblem("");
  }

  useEffect(() => () => {
    pending.current?.abort();
    if (active.current) void api.closeConversation(token, active.current.session_id).catch(() => {});
  }, [token]);

  async function open(signal: AbortSignal) {
    if (active.current) return active.current;
    const result = await api.startConversation(token, signal);
    if (signal.aborted) {
      void api.closeConversation(token, result.session_id).catch(() => {});
      return null;
    }
    active.current = result;
    setSession(result);
    return result;
  }

  async function run(action: (signal: AbortSignal) => Promise<void>) {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    const timeout = setTimeout(() => controller.abort(), 85_000);
    setBusy(true);
    setProblem("");
    try {
      await action(controller.signal);
    } catch (error) {
      if (pending.current !== controller) return;
      if (error instanceof ApiError && [401, 403, 404, 410].includes(error.status)) {
        end();
        void refresh();
      }
      setProblem(controller.signal.aborted ? "That took too long. Please try again." : messageFor(error));
    } finally {
      clearTimeout(timeout);
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
      }
    }
  }

  async function send(input: string | File, signal: AbortSignal) {
    const current = await open(signal);
    if (!current || signal.aborted) return;
    const result = await api.turn(token, current.session_id, input, signal);
    if (signal.aborted) return;
    setReply(result);
    if (typeof input === "string") setDraft("");
    await voice.play(result.audio_base64, result.audio_type);
  }

  function talk() {
    void run(async (signal) => {
      if (voice.recording) {
        const file = await voice.finish();
        if (!file) return;
        try { await send(file, signal); } finally { removeFile(file); }
      } else {
        const current = await open(signal);
        if (!current || signal.aborted) return;
        if (current.audio_input) await voice.record();
        else setTyping(true);
      }
    });
  }

  function readReminder(id: string) {
    void run(async (signal) => {
      const response = await api.reminderAudio(token, id, signal);
      if (response.status === 204) {
        setProblem("Reminder audio is unavailable. You can read the reminder on screen.");
        return;
      }
      const bytes = await response.bytes();
      if (signal.aborted) return;
      await voice.play(bytes, response.headers.get("Content-Type")?.split(";")[0] ?? null);
    });
  }

  function go(path: "/people" | "/memories") {
    end();
    router.push(path);
  }

  const name = household.profile.form_of_address || household.profile.preferred_name;
  return <Screen>
    <Title>Hello, {name}.</Title>
    <Body subtle>I’m Daylily, your AI companion.</Body>
    <Card>
      <Heading>Let’s talk</Heading>
      <Body>{busy ? "One moment…" : voice.recording ? "Listening. Tap Send voice when you’re ready." : voice.playing ? "Daylily is speaking." : "Take your time."}</Body>
      {(problem || voice.notice) && <Notice error>{problem || voice.notice}</Notice>}
      <Action title={voice.recording ? "Send voice" : session?.audio_input === false ? "Type a message" : "Talk"} disabled={busy} onPress={talk} />
      <View style={styles.row}>
        {!typing && <Action title="Type" secondary disabled={busy || voice.recording} onPress={() => {
          voice.stopPlayback(); setTyping(true);
        }} />}
        {voice.playing && <Action title="Stop audio" secondary onPress={voice.stopPlayback} />}
        {reply?.audio_base64 && !voice.playing && <Action title="Repeat" secondary disabled={busy || voice.recording}
          onPress={() => void voice.play(reply.audio_base64, reply.audio_type)} />}
        {(session || busy) && <Action title="End" secondary onPress={end} />}
      </View>
      {typing && <>
        <Field label="Your message" multiline value={draft} onChangeText={setDraft} maxLength={800} editable={!busy && !voice.recording} />
        <Action title="Send message" secondary disabled={busy || voice.recording || !draft.trim()}
          onPress={() => { voice.stopPlayback(); void run((signal) => send(draft.trim(), signal)); }} />
      </>}
      {reply && <View accessibilityLiveRegion="polite"><Notice>{reply.reply}</Notice></View>}
      {reply?.action === "contacts" && <Action title="Open trusted contacts" secondary onPress={() => go("/people")} />}
    </Card>
    <Today token={token} onAccessChanged={refresh} read={readReminder} blocked={busy || voice.recording || voice.playing} />
    <Action title="My people and trusted contacts" secondary onPress={() => go("/people")} />
    {household.memory && <Action title="My memories" secondary onPress={() => go("/memories")} />}
  </Screen>;
}
