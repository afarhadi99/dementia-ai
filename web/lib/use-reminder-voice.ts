"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { MedicationOccurrence } from "@/lib/medication-api";

export function useReminderVoice() {
  const session = useRef<AbortController | null>(null);
  const [reading, setReading] = useState<string | null>(null);
  const [voiceNotice, setVoiceNotice] = useState("");

  const stop = useCallback(() => {
    session.current?.abort();
    session.current = null;
    setReading(null);
    setVoiceNotice("");
  }, []);

  const read = useCallback(async (item: MedicationOccurrence) => {
    stop();
    if (document.visibilityState !== "visible") return;
    const controller = new AbortController();
    const signal = controller.signal;
    session.current = controller;
    setReading(item.id);
    function failed() {
      if (signal.aborted) return;
      stop();
      setVoiceNotice("The voice couldn’t play. You can read the reminder here.");
    }
    const timeout = window.setTimeout(failed, 15_000);
    try {
      const response = await fetch("/api/household/medications/occurrences/" + encodeURIComponent(item.id) + "/audio", {
        method: "POST", headers: { "X-Companion-Request": "1" }, cache: "no-store",
        signal,
      });
      if (!response.ok) throw new Error();
      if (signal.aborted) return;
      if (response.status === 204) {
        const synth = window.speechSynthesis;
        const voice = synth?.getVoices().find((option) => option.localService && /^en\b/i.test(option.lang));
        if (!voice) throw new Error();
        const speech = new SpeechSynthesisUtterance(item.wording);
        speech.voice = voice;
        speech.rate = 0.9;
        speech.onend = () => { if (!signal.aborted) stop(); };
        speech.onerror = failed;
        signal.addEventListener("abort", () => {
          speech.onend = speech.onerror = null;
          synth.cancel();
        }, { once: true });
        synth.speak(speech);
        return;
      }
      const wav = await response.blob();
      if (signal.aborted) return;
      const url = URL.createObjectURL(wav);
      const player = new Audio(url);
      signal.addEventListener("abort", () => {
        player.onended = player.onerror = null;
        player.pause();
        player.removeAttribute("src");
        player.load();
        URL.revokeObjectURL(url);
      }, { once: true });
      player.onended = () => { if (!signal.aborted) stop(); };
      player.onerror = failed;
      await player.play();
    } catch {
      failed();
    } finally {
      window.clearTimeout(timeout);
    }
  }, [stop]);

  useEffect(() => () => { session.current?.abort(); }, []);
  return { reading, voiceNotice, read, stop };
}
