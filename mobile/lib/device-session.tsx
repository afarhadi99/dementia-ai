import { createContext, use, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { AppState } from "react-native";
import * as SecureStore from "expo-secure-store";

import { ApiError, api, messageFor, type Household, webOrigin } from "./api";

const key = "daylily.device." + webOrigin.replace(/[^a-zA-Z0-9.-]/g, "_");
type PairedDevice = { token: string; household: Household };

const DeviceContext = createContext<{
  device: PairedDevice | null;
  loading: boolean;
  problem: string;
  pair: (code: string) => Promise<void>;
  unpair: () => Promise<void>;
  refresh: () => Promise<void>;
} | null>(null);

export function DeviceSessionProvider({ children }: { children: ReactNode }) {
  const token = useRef<string | null>(null);
  const check = useRef<AbortController | null>(null);
  const [device, setDevice] = useState<PairedDevice | null>(null);
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState("");

  const refresh = useCallback(async () => {
    check.current?.abort();
    const controller = new AbortController();
    check.current = controller;
    const signal = controller.signal;
    try {
      const stored = token.current ?? await SecureStore.getItemAsync(key);
      if (signal.aborted) return;
      token.current = stored;
      if (!stored) {
        setDevice(null);
        return;
      }
      const household = await api.state(stored, signal);
      if (!signal.aborted) {
        setDevice({ token: stored, household });
        setProblem("");
      }
    } catch (error) {
      if (signal.aborted) return;
      setDevice(null);
      if (error instanceof ApiError && error.status === 401) {
        token.current = null;
        await SecureStore.deleteItemAsync(key).catch(() => {});
        setProblem("This device is no longer paired. Enter a new code from household settings.");
      } else {
        setProblem(messageFor(error));
      }
    } finally {
      if (!signal.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const interval = setInterval(() => {
      if (token.current && AppState.currentState === "active") void refresh();
    }, 15_000);
    const listener = AppState.addEventListener("change", (state) => {
      if (state === "active") void refresh();
      else if (state === "background") {
        check.current?.abort();
        setDevice(null);
        setLoading(true);
      }
    });
    return () => {
      check.current?.abort();
      clearInterval(interval);
      listener.remove();
    };
  }, [refresh]);

  async function pair(code: string) {
    check.current?.abort();
    const result = await api.pair(code);
    try {
      await SecureStore.setItemAsync(key, result.access_token, { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY });
    } catch (error) {
      await api.unpair(result.access_token).catch(() => {});
      throw error;
    }
    token.current = result.access_token;
    setProblem("");
    setLoading(false);
    if (AppState.currentState === "active") setDevice({ token: result.access_token, household: result.household });
  }

  async function unpair() {
    check.current?.abort();
    const stored = token.current;
    if (stored) await api.unpair(stored);
    token.current = null;
    setDevice(null);
    await SecureStore.deleteItemAsync(key);
  }

  return <DeviceContext value={{ device, loading, problem, pair, unpair, refresh }}>{children}</DeviceContext>;
}

export function useDeviceSession() {
  const value = use(DeviceContext);
  if (!value) throw new Error("DeviceSessionProvider is missing.");
  return value;
}
