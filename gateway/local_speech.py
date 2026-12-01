"""Optional CPU transcription for local conversations."""

from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import Lock

_busy = Lock()
_sample_rate = 16000
_max_seconds = 60


@lru_cache(maxsize=1)
def _load_model(model_path: str):
    weights = Path(model_path)
    if not weights.is_dir():
        raise RuntimeError("The local speech model folder is unavailable.")
    # faster-whisper can try a Hub tokenizer when the local file is absent.
    if not (weights / "tokenizer.json").is_file():
        raise RuntimeError("The local speech model folder requires tokenizer.json.")
    from faster_whisper import WhisperModel

    return WhisperModel(model_path, device="cpu", compute_type="int8", local_files_only=True)


def _decode(clip: bytes):
    import av
    import numpy as np

    # Restrict demuxers and nested protocol access for browser audio uploads.
    options = {"format_whitelist": "matroska,webm,mov,mp4,m4a,3gp,3g2,mj2,ogg,wav", "protocol_whitelist": "pipe"}
    chunks = []
    samples = 0
    try:
        with av.open(BytesIO(clip), options=options) as audio:
            if not audio.streams.audio:
                raise ValueError("No audio track.")
            resampler = av.AudioResampler(format="flt", layout="mono", rate=_sample_rate)
            for frame in audio.decode(audio=0):
                for block in resampler.resample(frame):
                    samples += block.samples
                    if samples > _sample_rate * _max_seconds:
                        raise ValueError("Please use a recording under one minute.")
                    chunks.append(block.to_ndarray().flatten())
            for block in resampler.resample(None):
                samples += block.samples
                chunks.append(block.to_ndarray().flatten())
    except (av.FFmpegError, EOFError) as exc:
        raise ValueError("Unable to read this recording.") from exc
    if not samples or samples > _sample_rate * _max_seconds:
        raise ValueError("Please use a short recording with audible speech.")
    return np.concatenate(chunks)


def transcribe(clip: bytes, model_path: str) -> str:
    # A cancelled HTTP request can leave its CPU job finishing in the thread.
    # Reject overlapping requests rather than accumulating stale recordings.
    if not _busy.acquire(blocking=False):
        raise RuntimeError("Local transcription is busy.")
    try:
        try:
            model = _load_model(model_path)
        except (ImportError, OSError, ValueError) as exc:
            raise RuntimeError("The local speech recognizer is unavailable.") from exc
        waveform = _decode(clip)
        segments, _ = model.transcribe(
            waveform, language="en", vad_filter=True, beam_size=1, condition_on_previous_text=False
        )
        result = " ".join(segment.text.strip() for segment in segments).strip()
        if not result:
            raise ValueError("No speech was detected.")
        return result
    finally:
        _busy.release()
