import { useCallback, useEffect, useState } from "react";
import { Alert, View } from "react-native";

import { Action, Body, Card, Field, Heading, Notice, Screen, styles } from "@/components/ui";
import { ApiError, api, messageFor, type Memory, type Note } from "@/lib/api";
import { useDeviceSession } from "@/lib/device-session";

export default function Memories() {
  const { device, refresh } = useDeviceSession();
  const token = device?.token;
  const revision = device?.household.memory?.revision;
  const [memory, setMemory] = useState<Memory | null>(null);
  const [problem, setProblem] = useState("");
  const [editing, setEditing] = useState<Note | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);

  const read = useCallback(async (signal?: AbortSignal) => {
    if (!token) return;
    try {
      const result = await api.memories(token, signal);
      if (!signal?.aborted) setMemory(result);
    } catch (error) {
      if (signal?.aborted) return;
      setMemory(null);
      setProblem(messageFor(error));
      if (error instanceof ApiError && [401, 403].includes(error.status)) void refresh();
    }
  }, [refresh, token]);

  useEffect(() => {
    const controller = new AbortController();
    void read(controller.signal);
    return () => controller.abort();
  }, [read, revision]);

  if (!token) return null;

  async function save(operation: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setProblem("");
    try {
      await operation();
      setEditing(null);
      await read();
      void refresh();
    } catch (error) {
      setProblem(messageFor(error));
      await read();
    } finally {
      setBusy(false);
    }
  }

  function forget(note: Note) {
    if (!token || busy) return;
    Alert.alert("Forget this note?", "Daylily will remove it from your saved memories.", [
      { text: "Cancel", style: "cancel" },
      { text: "Forget", style: "destructive", onPress: () => void save(() => api.forgetMemory(token, note.id)) },
    ]);
  }

  return <Screen>
    {!!problem && <Notice error>{problem}</Notice>}
    {!memory ? problem ? <Action title="Try again" onPress={() => { setProblem(""); void read(); }} /> : <Body>Opening your memories…</Body> :
      <>
        <Card tint>
          <Heading>Memory is {memory.enabled ? "on" : "off"}</Heading>
          <Body>With memory on, Daylily can save short notes and use cloud search to find them in a later conversation.</Body>
          <Action title={memory.enabled ? "Turn memory off" : "Turn memory on"} disabled={busy}
            onPress={() => void save(() => api.setMemory(token, !memory.enabled))} />
        </Card>
        <Heading>Saved notes</Heading>
        {!memory.notes.length && <Body subtle>When memory is on, try saying “Remember that I like gardening.”</Body>}
        {memory.notes.map((note) => <Card key={note.id}>
          {editing?.id === note.id ? <>
            <Field label="Memory note" value={draft} onChangeText={setDraft} multiline maxLength={300} editable={!busy} />
            <View style={styles.row}>
              <Action title="Save note" disabled={busy || !draft.trim()} onPress={() => void save(() => api.correctMemory(token, editing, draft.trim()))} />
              <Action title="Cancel" secondary disabled={busy} onPress={() => setEditing(null)} />
            </View>
          </> : <>
            <Body>{note.content}</Body>
            <View style={styles.row}>
              <Action title="Edit" label={"Edit memory: " + note.content} secondary disabled={busy} onPress={() => { setDraft(note.content); setEditing(note); }} />
              <Action title="Forget" label={"Forget memory: " + note.content} secondary disabled={busy} onPress={() => forget(note)} />
            </View>
          </>}
        </Card>)}
      </>}
  </Screen>;
}
