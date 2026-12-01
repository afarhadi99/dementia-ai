"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { closeSession, GatewayError, sendTurn, startSession, type Session, type Turn } from "@/lib/gateway";
import demoVoice from "@/lib/demo-voice.json";

type Activity = "idle" | "connecting" | "ready" | "permission" | "recording" | "waiting";
type Voice = "silent" | "speaking" | "paused";
type Message = { text: string } | { audio: Blob };
type Caption = Turn & { useDemoAudio?: boolean; localVoice?: boolean };
type Recording = { recorder: MediaRecorder; stream: MediaStream; timer: number };

const clips: Readonly<Record<string, string>> = demoVoice.clips;
const greeting: Caption = {
  transcript: null,
  reply: demoVoice.greeting,
  audio_base64: null,
  audio_type: null,
  useDemoAudio: true,
};

const recordingTypes = ["audio/webm;codecs=opus", "audio/mp4", "audio/ogg;codecs=opus"];
const playbackHelp = "The voice couldn’t play. You can read the reply below or try Repeat.";

function stopTracks(stream: MediaStream) {
  stream.getTracks().forEach((track) => track.stop());
}

function pausedDuringStart(error: unknown, player: HTMLAudioElement) {
  return error instanceof DOMException && error.name === "AbortError" && player.paused;
}

function playClip(player: HTMLAudioElement, source: string, finished: (error?: boolean) => void) {
  player.src = source;
  player.onended = () => finished();
  player.onerror = () => finished(true);
  void player.play().catch((error: unknown) => {
    if (!pausedDuringStart(error, player)) finished(true);
  });
}

export function useConversation(privateSession = false, onAccessChanged?: () => void) {
  const [activity, setActivity] = useState<Activity>("idle");
  const [voice, setVoice] = useState<Voice>("silent");
  const [session, setSession] = useState<Session | null>(null);
  const [caption, setCaption] = useState<Caption | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [playbackNotice, setPlaybackNotice] = useState<string | null>(null);
  const [ended, setEnded] = useState(false);

  const activityRef = useRef<Activity>("idle");
  const currentSession = useRef<Session | null>(null);
  const generation = useRef(0);
  const playbackGeneration = useRef(0);
  const audio = useRef<HTMLAudioElement | null>(null);
  const speech = useRef<SpeechSynthesisUtterance | null>(null);
  const recording = useRef<Recording | null>(null);
  const request = useRef<AbortController | null>(null);

  function changeActivity(next: Activity) {
    activityRef.current = next;
    setActivity(next);
  }

  const stopPlayback = useCallback(() => {
    playbackGeneration.current += 1;
    if (speech.current) {
      speech.current = null;
      window.speechSynthesis.cancel();
    }
    const player = audio.current;
    if (player) {
      player.onended = null;
      player.onerror = null;
      player.pause();
      player.removeAttribute("src");
      player.load();
    }
    setVoice("silent");
  }, []);

  function play(reply: Caption) {
    stopPlayback();
    setPlaybackNotice(null);
    const playback = playbackGeneration.current;

    function finished(error = false) {
      if (playback !== playbackGeneration.current) return;
      stopPlayback();
      if (error) setPlaybackNotice(playbackHelp);
    }

    const source = reply.audio_base64 && reply.audio_type?.startsWith("audio/")
      ? `data:${reply.audio_type};base64,${reply.audio_base64}`
      : reply.useDemoAudio ? clips[reply.reply] : undefined;
    if (!source) {
      const synth = window.speechSynthesis;
      const voice = reply.localVoice && synth?.getVoices().find((v) => v.localService && /^en\b/i.test(v.lang));
      if (voice) {
        const utterance = new SpeechSynthesisUtterance(reply.reply);
        utterance.voice = voice;
        utterance.rate = 0.9;
        utterance.onend = () => finished();
        utterance.onerror = () => finished(true);
        speech.current = utterance;
        setVoice("speaking");
        synth.speak(utterance);
        return;
      }
      finished(true);
      return;
    }
    const player = audio.current ?? new Audio();
    audio.current = player;
    setVoice("speaking");
    playClip(player, source, finished);
  }

  async function connect(revision: number) {
    changeActivity("connecting");
    try {
      const opened = await startSession(privateSession);
      if (generation.current !== revision) {
        void closeSession(opened);
        return null;
      }
      currentSession.current = opened;
      setSession(opened);
      changeActivity("ready");
      return opened;
    } catch (error) {
      if (generation.current === revision) {
        stopPlayback();
        setCaption(null);
        changeActivity("idle");
        setNotice("Daylily couldn’t connect. Try Talk again in a moment.");
        if (privateSession && error instanceof GatewayError && [401, 403].includes(error.status)) onAccessChanged?.();
      }
      return null;
    }
  }

  function begin() {
    if (activityRef.current !== "idle") return;
    setEnded(false);
    setNotice(null);
    const introduction = privateSession
      ? { ...greeting, reply: demoVoice.householdGreeting }
      : greeting;
    setCaption(introduction);
    play(introduction);
    void connect(generation.current);
  }

  async function submit(message: Message) {
    if (activityRef.current !== "idle" && activityRef.current !== "ready") return false;
    const revision = generation.current;
    setEnded(false);
    stopPlayback();
    setNotice(null);
    setPlaybackNotice(null);

    const activeSession = currentSession.current ?? await connect(revision);
    if (!activeSession || generation.current !== revision) return false;

    changeActivity("waiting");
    const controller = new AbortController();
    request.current = controller;
    const timeout = window.setTimeout(() => controller.abort(), 85_000);
    try {
      const response = await sendTurn(activeSession, message, controller.signal);
      if (generation.current !== revision) return false;
      const reply = { ...response, useDemoAudio: activeSession.mode === "demo", localVoice: activeSession.mode === "household" };
      setCaption(reply);
      changeActivity("ready");
      play(reply);
      return true;
    } catch (error) {
      if (generation.current !== revision) return false;
      changeActivity("ready");
      if (error instanceof GatewayError && [401, 403, 404, 410].includes(error.status)) {
        currentSession.current = null;
        setSession(null);
        setCaption(null);
        changeActivity("idle");
        setNotice("This conversation expired. Start again with Talk or send a message.");
        if (privateSession) onAccessChanged?.();
      } else if ("audio" in message && error instanceof GatewayError && error.status === 422) {
        setNotice("Daylily couldn’t understand that recording. Try again or type your message.");
      } else {
        setNotice("Daylily couldn’t reply. Try sending your message again.");
      }
      return false;
    } finally {
      window.clearTimeout(timeout);
      if (request.current === controller) request.current = null;
    }
  }

  const cancelRecording = useCallback(() => {
    const active = recording.current;
    if (!active) return;
    recording.current = null;
    window.clearTimeout(active.timer);
    if (active.recorder.state !== "inactive") active.recorder.stop();
    stopTracks(active.stream);
  }, []);

  async function record() {
    if (activityRef.current !== "ready" || !currentSession.current) return false;
    const revision = generation.current;
    stopPlayback();
    setNotice(null);
    setPlaybackNotice(null);

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setNotice("The microphone is unavailable in this browser. You can type your message.");
      return false;
    }

    changeActivity("permission");
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (generation.current !== revision) {
        stopTracks(stream);
        return false;
      }

      const mimeType = recordingTypes.find((type) => MediaRecorder.isTypeSupported(type));
      const recorder = new MediaRecorder(stream, { mimeType, audioBitsPerSecond: 48_000 });
      const chunks: Blob[] = [];
      recorder.ondataavailable = ({ data }) => {
        if (recording.current?.recorder === recorder && data.size) chunks.push(data);
      };
      recorder.onstop = () => {
        if (recording.current?.recorder !== recorder) return;
        window.clearTimeout(recording.current.timer);
        stopTracks(recording.current.stream);
        recording.current = null;
        changeActivity("ready");
        const clip = new Blob(chunks, { type: chunks[0]?.type || recorder.mimeType });
        if (clip.size) void submit({ audio: clip });
        else setNotice("Daylily didn’t hear a recording. Try again or type your message.");
      };
      recorder.onerror = () => {
        if (recording.current?.recorder !== recorder) return;
        cancelRecording();
        changeActivity("ready");
        setNotice("The microphone stopped working. You can try again or type your message.");
      };

      recorder.start();
      const timer = window.setTimeout(() => {
        cancelRecording();
        changeActivity("ready");
        setNotice("That recording reached the one-minute limit. Try a shorter recording or type your message.");
      }, 60_000);
      recording.current = { recorder, stream, timer };
      changeActivity("recording");
      return true;
    } catch (error) {
      if (stream) stopTracks(stream);
      if (generation.current !== revision) return false;
      changeActivity("ready");
      setNotice(error instanceof DOMException && error.name === "NotAllowedError"
        ? "Microphone permission is off. Allow it in your browser or type your message."
        : "Daylily couldn’t open the microphone. Try again or type your message.");
      return false;
    }
  }

  function sendRecording() {
    const recorder = recording.current?.recorder;
    if (recorder?.state === "recording") recorder.stop();
  }

  function pauseOrResume() {
    if (voice === "speaking") {
      audio.current?.pause();
      if (speech.current) window.speechSynthesis.pause();
      setVoice("paused");
    } else if (voice === "paused") {
      const playback = playbackGeneration.current;
      if (speech.current) {
        window.speechSynthesis.resume();
        setVoice("speaking");
        return;
      }
      const player = audio.current;
      void player?.play().catch((error: unknown) => {
        if (playback !== playbackGeneration.current || pausedDuringStart(error, player)) return;
        stopPlayback();
        setPlaybackNotice(playbackHelp);
      });
      setVoice("speaking");
    }
  }

  const release = useCallback(() => {
    generation.current += 1;
    request.current?.abort();
    cancelRecording();
    stopPlayback();
    if (currentSession.current) void closeSession(currentSession.current);
    currentSession.current = null;
  }, [cancelRecording, stopPlayback]);

  useEffect(() => {
    const onPageHide = (event: PageTransitionEvent) => {
      if (event.persisted) end();
      else release();
    };
    function end() {
      release();
      activityRef.current = "idle";
      setActivity("idle");
      setSession(null);
      setCaption(null);
      setNotice(null);
      setPlaybackNotice(null);
      setEnded(true);
    }
    window.addEventListener("pagehide", onPageHide);
    return () => {
      window.removeEventListener("pagehide", onPageHide);
      release();
    };
  }, [release]);

  function end() {
    release();
    changeActivity("idle");
    setSession(null);
    setCaption(null);
    setNotice(null);
    setPlaybackNotice(null);
    setEnded(true);
  }

  return {
    activity, voice, session, caption, notice, playbackNotice, ended,
    audioInput: session?.audio_input ?? session?.mode === "modal",
    /** The action the latest reply asked for, such as offering trusted contacts. Cleared with the captions. */
    lastAction: caption?.action ?? null,
    begin, end, record, sendRecording, submit, pauseOrResume, stopPlayback,
    repeat: () => caption && play(caption),
  };
}
