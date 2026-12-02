import { useCallback, useEffect, useRef, useState } from "react";
import { AppState } from "react-native";
import { AudioModule, RecordingPresets, setAudioModeAsync, useAudioPlayer, useAudioPlayerStatus, useAudioRecorder } from "expo-audio";
import { File, Paths } from "expo-file-system";

export function removeFile(file: File | null) {
  try { if (file?.exists) file.delete(); } catch { /* The operating system may already have removed the cache file. */ }
}

export function useVoice() {
  const recorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY);
  const player = useAudioPlayer(null);
  const status = useAudioPlayerStatus(player);
  const recording = useRef(false);
  const generation = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const replyFile = useRef<File | null>(null);
  const [recordingNow, setRecordingNow] = useState(false);
  const [notice, setNotice] = useState("");

  const stopPlayback = useCallback(() => {
    try { player.pause(); player.replace(null); } catch { /* The player can be released during unmount. */ }
    removeFile(replyFile.current);
    replyFile.current = null;
  }, [player]);

  const finish = useCallback(async () => {
    if (!recording.current) return null;
    recording.current = false;
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    setRecordingNow(false);
    try {
      await recorder.stop();
      return recorder.uri ? new File(recorder.uri) : null;
    } finally {
      await setAudioModeAsync({ allowsRecording: false }).catch(() => {});
    }
  }, [recorder]);

  const cancel = useCallback(() => {
    generation.current += 1;
    stopPlayback();
    void finish().then(removeFile).catch(() => {});
  }, [finish, stopPlayback]);

  useEffect(() => {
    const listener = AppState.addEventListener("change", (state) => { if (state === "background") cancel(); });
    return () => { listener.remove(); cancel(); };
  }, [cancel]);

  async function record() {
    const current = ++generation.current;
    stopPlayback();
    setNotice("");
    const permission = await AudioModule.requestRecordingPermissionsAsync();
    if (!permission.granted) {
      setNotice("Microphone access is off. You can type your message or allow the microphone in Settings.");
      return;
    }
    if (current !== generation.current || AppState.currentState !== "active") return;
    try {
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await recorder.prepareToRecordAsync();
      if (current !== generation.current) {
        await recorder.stop().catch(() => {});
        if (recorder.uri) removeFile(new File(recorder.uri));
        return;
      }
      recorder.record();
      recording.current = true;
      setRecordingNow(true);
      timer.current = setTimeout(() => {
        void finish().then(removeFile).catch(() => {});
        setNotice("Recording reached one minute. Try a shorter message.");
      }, 60_000);
    } catch {
      await setAudioModeAsync({ allowsRecording: false }).catch(() => {});
      setNotice("The microphone didn’t start. You can try again or type your message.");
    }
  }

  async function play(audio: string | Uint8Array | null, type: string | null) {
    if (!audio || !type) return;
    stopPlayback();
    const current = generation.current;
    setNotice("");
    try {
      const extension = { "audio/wav": "wav", "audio/x-wav": "wav", "audio/mpeg": "mp3", "audio/mp3": "mp3" }[type];
      if (!extension) throw new Error("Unsupported audio.");
      const file = new File(Paths.cache, "daylily-reply-" + Date.now() + "." + extension);
      if (typeof audio === "string") file.write(audio, { encoding: "base64" });
      else file.write(audio);
      replyFile.current = file;
      await setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true });
      if (current !== generation.current || AppState.currentState !== "active") return;
      player.replace(file.uri);
      player.play();
    } catch {
      stopPlayback();
      setNotice("The voice couldn’t play. You can read the reply.");
    }
  }

  return { notice, recording: recordingNow, playing: status.playing, record, finish, play, stopPlayback, cancel };
}
