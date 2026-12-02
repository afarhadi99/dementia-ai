"""Proxy-authenticated CPU speech synthesis for verified phone playback."""

import wave
from io import BytesIO
from pathlib import Path

import modal

VOICE = "en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx"
VOICE_DIR = Path("/voice")


def download_voice():
    from huggingface_hub import snapshot_download

    snapshot_download("rhasspy/piper-voices", revision="5ec43b186ef915a195d3ddbcfd9916e76c503c3f",
                      local_dir=VOICE_DIR, allow_patterns=[VOICE, VOICE + ".json"])


image = (modal.Image.debian_slim(python_version="3.11")
         .uv_pip_install("huggingface-hub==0.36.0", "piper-tts==1.4.1", "fastapi==0.136.0")
         .run_function(download_voice))
app = modal.App("daylily-phone-speech")


@app.cls(image=image, cpu=1, memory=512, timeout=15, max_containers=2)
class PhoneSpeech:
    @modal.enter()
    def load(self):
        from piper import PiperVoice, SynthesisConfig

        self.voice = PiperVoice.load(VOICE_DIR / VOICE)
        self.voice.use_tashkeel = False
        self.config = SynthesisConfig(length_scale=1.12)

    @modal.fastapi_endpoint(method="POST", label="daylily-phone-speech", requires_proxy_auth=True)
    def speak(self, payload: dict[str, str]):
        from fastapi import HTTPException, Response

        text = payload.get("text", "").strip()
        if not text or len(text) > 1000:
            raise HTTPException(422, "A short line of text is required.")
        buffer = BytesIO()
        with wave.open(buffer, "wb") as output:
            self.voice.synthesize_wav(text, output, syn_config=self.config)
        return Response(buffer.getvalue(), media_type="audio/wav", headers={"Cache-Control": "no-store"})
