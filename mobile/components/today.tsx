import { useCallback, useEffect, useRef, useState } from "react";
import { Action, Body, Card, Heading, Notice, styles } from "./ui";
import { View } from "react-native";
import { ApiError, api, messageFor, reminderTime, type Reminder } from "@/lib/api";

export function Today({ token, onAccessChanged, read, blocked }: {
  token: string; onAccessChanged: () => Promise<void>; read: (id: string) => void; blocked: boolean;
}) {
  const [items, setItems] = useState<Reminder[]>([]);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [working, setWorking] = useState(false);
  const [loading, setLoading] = useState(true);
  const request = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const expire = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refresh = useCallback(async () => {
    if (!mounted.current) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const { signal } = controller;
    try {
      let today = await api.today(token, signal);
      const due = today.items.filter((item) => item.status === "due" && item.actionable);
      for (const item of due) {
        if (signal.aborted) return;
        try {
          await api.reminderAction(token, item.id, "deliver", signal);
        } catch (error) {
          if (!(error instanceof ApiError && [404, 409, 410].includes(error.status))) throw error;
        }
      }
      if (due.length) today = await api.today(token, signal);
      if (signal.aborted) return;
      setItems(today.items.filter((item) => item.status === "upcoming" || (item.status === "delivered" && item.actionable)));
      if (expire.current) clearTimeout(expire.current);
      const expiries = today.items.filter((item) => item.status === "delivered" && item.actionable)
        .map((item) => item.due_at + 900);
      if (expiries.length) {
        const first = Math.min(...expiries);
        expire.current = setTimeout(() => {
          setItems((current) => current.filter((item) => item.status !== "delivered" || item.due_at + 900 > first));
        }, Math.max(0, (first - today.server_now) * 1000));
      }
      setProblem("");
    } catch (error) {
      if (signal.aborted) return;
      setItems([]);
      setProblem(messageFor(error));
      if (error instanceof ApiError && [401, 403].includes(error.status)) void onAccessChanged();
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, [onAccessChanged, token]);

  useEffect(() => {
    mounted.current = true;
    void refresh();
    const interval = setInterval(refresh, 10_000);
    return () => {
      mounted.current = false;
      clearInterval(interval);
      if (expire.current) clearTimeout(expire.current);
      request.current?.abort();
    };
  }, [refresh]);

  async function respond(item: Reminder, action: "acknowledge" | "decline") {
    if (working) return;
    setWorking(true);
    setNotice("");
    try {
      await api.reminderAction(token, item.id, action);
      setItems((previous) => previous.filter(({ id }) => id !== item.id));
      setNotice(action === "acknowledge" ? "You acknowledged the reminder." : "You declined the reminder.");
    } catch (error) {
      setNotice(messageFor(error));
    } finally {
      await refresh();
      setWorking(false);
    }
  }

  const due = items.filter((item) => item.status === "delivered");
  const next = items.find((item) => item.status === "upcoming");
  return <Card tint>
    <Heading>Today’s reminders</Heading>
    {problem && <Notice error>{problem}</Notice>}
    {notice && <Notice>{notice}</Notice>}
    {due.map((item) => <Card key={item.id}>
      <Heading>{item.name}</Heading>
      <Body subtle>{reminderTime(item)}</Body>
      <Body>{item.wording}</Body>
      <View style={styles.row}>
        <Action title="I heard you" disabled={working} label={"I heard the " + item.name + " reminder"} onPress={() => void respond(item, "acknowledge")} />
        <Action title="Decline" secondary disabled={working} label={"Decline the " + item.name + " reminder"} onPress={() => void respond(item, "decline")} />
      </View>
      <Action title="Read aloud" secondary disabled={blocked} label={"Read the " + item.name + " reminder aloud"} onPress={() => read(item.id)} />
    </Card>)}
    {next ? <Body>Next at {reminderTime(next)} · {next.name}</Body>
      : !loading && !problem && !due.length ? <Body subtle>No more reminders scheduled today.</Body> : null}
    {loading && <Body subtle>Checking reminders…</Body>}
  </Card>;
}
