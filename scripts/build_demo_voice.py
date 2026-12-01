"""Generate the synthetic profile's bundled voice clips using a local Piper model."""

import argparse
import json
import subprocess
import tempfile
import wave
from pathlib import Path

from piper import PiperVoice, SynthesisConfig

from gateway.conversation import demo_reply


ROOT = Path(__file__).resolve().parents[1]
GREETING = "Hello, June. I’m Daylily, your AI companion. Would you like to talk about Maya?"
HOUSEHOLD_GREETING = "Hello. I’m Daylily, your AI companion. What would you like to talk about?"
EXAMPLES = {
    "medicine": "What about my medication?",
    "ready": "repeat",
    "june": "What is my name?",
    "companion": "Who are you?",
    "new-session": "What did we talk about?",
    "maya": "Who is my granddaughter?",
    "garden": "What do I grow in my garden?",
    "hello": "hello",
    "thanks": "thank you",
    "unknown": "What is my address?",
}


def build(model_path):
    voice = PiperVoice.load(model_path)
    config = SynthesisConfig(length_scale=1.12)
    folder = ROOT / "web/public/demo-voice"
    folder.mkdir(exist_ok=True)
    replies = {name: demo_reply(query, []) for name, query in EXAMPLES.items()}
    replies["tomatoes"] = demo_reply("What kind?", [{"role": "assistant", "content": replies["garden"]}])
    replies["greeting"] = GREETING
    replies["household-greeting"] = HOUSEHOLD_GREETING
    manifest = {}
    with tempfile.TemporaryDirectory() as scratch:
        for name, text in replies.items():
            wav_path = Path(scratch) / "voice.wav"
            with wave.open(str(wav_path), "wb") as audio:
                voice.synthesize_wav(text, audio, syn_config=config)
            subprocess.run(
                ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(wav_path),
                 "-codec:a", "libmp3lame", "-b:a", "64k", str(folder / f"{name}.mp3")], check=True
            )
            manifest[text] = f"/demo-voice/{name}.mp3"
    (ROOT / "web/lib/demo-voice.json").write_text(
        json.dumps({"greeting": GREETING, "householdGreeting": HOUSEHOLD_GREETING, "clips": manifest}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    build(parser.parse_args().model)
