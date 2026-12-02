"""Bounded, proxy-authenticated Whisper transcription for private companion turns."""

from pathlib import Path

import modal
from fastapi import Request

WEIGHTS = Path("/whisper")


def download_whisper():
    from huggingface_hub import snapshot_download

    snapshot_download(
        "Systran/faster-whisper-base.en", revision="3d3d5dee26484f91867d81cb899cfcf72b96be6c",
        local_dir=WEIGHTS, allow_patterns=["*.json", "model.bin", "vocabulary.txt", "README.md"],
    )


image = (
    modal.Image.debian_slim(python_version="3.11")
    .uv_pip_install("huggingface-hub==0.36.0", "faster-whisper==1.2.1", "fastapi==0.136.0",
                    "python-multipart==0.0.34")
    .run_function(download_whisper)
    .env({"HF_HUB_OFFLINE": "1"})
    .add_local_python_source("inference")
)
app = modal.App("daylily-companion-transcription")


def recording_format(media_type: str, clip: bytes) -> str:
    from fastapi import HTTPException

    from inference.turn import AUDIO_FORMATS

    media_type = media_type.partition(";")[0].strip().lower()
    if media_type in {"audio/m4a", "audio/x-m4a"}:
        return "mov"
    if media_type in AUDIO_FORMATS:
        return AUDIO_FORMATS[media_type]
    if media_type in {"", "application/octet-stream"}:
        if clip[4:8] == b"ftyp":
            return "mov"
        if clip.startswith(b"RIFF") and clip[8:12] == b"WAVE":
            return "wav"
        if clip.startswith(b"OggS"):
            return "ogg"
        if clip.startswith(b"\x1a\x45\xdf\xa3"):
            return "matroska"
    raise HTTPException(415, "Use a supported short voice recording.")


@app.cls(image=image, cpu=2, memory=1536, timeout=40, max_containers=2)
class CompanionTranscription:
    @modal.enter()
    def load(self):
        from faster_whisper import WhisperModel

        self.model = WhisperModel(str(WEIGHTS), device="cpu", compute_type="int8", cpu_threads=2,
                                  local_files_only=True)

    def recognize(self, clip: bytes, audio_format: str) -> str:
        from inference.turn import decode_audio

        waveform = decode_audio(clip, audio_format)
        segments, _ = self.model.transcribe(
            waveform, language="en", beam_size=1, vad_filter=True,
            condition_on_previous_text=False,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()

    @modal.fastapi_endpoint(method="POST", label="daylily-companion-transcription", requires_proxy_auth=True)
    async def transcribe(self, request: Request):
        from fastapi import HTTPException
        from fastapi.responses import JSONResponse
        from starlette.concurrency import run_in_threadpool

        from inference.turn import MAX_AUDIO_BYTES, MAX_TEXT, QUIET_REPLY

        clip = bytearray()
        async for chunk in request.stream():
            if len(clip) + len(chunk) > MAX_AUDIO_BYTES:
                raise HTTPException(413, "The recording is too large.")
            clip.extend(chunk)
        if not clip:
            raise HTTPException(422, QUIET_REPLY)
        audio = bytes(clip)
        audio_format = recording_format(request.headers.get("content-type", ""), audio)
        text = await run_in_threadpool(self.recognize, audio, audio_format)
        if not text:
            raise HTTPException(422, QUIET_REPLY)
        if len(text) > MAX_TEXT:
            raise HTTPException(422, "Please try a shorter message.")
        return JSONResponse({"text": text}, headers={"Cache-Control": "no-store"})
