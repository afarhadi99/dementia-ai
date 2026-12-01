"""Optional Piper synthesis using an operator-configured local voice."""

import wave
from dataclasses import replace
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from threading import Lock

_busy = Lock()


@lru_cache(maxsize=1)
def _load_voice(model_path: str):
    from piper import PhonemeType, PiperVoice, SynthesisConfig

    weights = Path(model_path).expanduser()
    config = Path(f"{weights}.json")
    if weights.suffix != ".onnx" or not weights.is_file() or not config.is_file():
        raise ValueError(
            "The local voice requires ONNX weights and the matching JSON configuration."
        )
    voice = PiperVoice.load(weights, config_path=config)
    if voice.config.phoneme_type == PhonemeType.PINYIN:
        raise ValueError("Choose a voice with a fully local phonemizer.")
    voice.use_tashkeel = False
    return voice, SynthesisConfig(length_scale=1.12)


def synthesize(reply: str, model_path: str, speed: float | None = None) -> bytes:
    """Return WAV bytes, or b"" when busy or silent. `speed` 1.0 is Piper's normal pace; lower
    is slower. Without it the voice keeps its default slightly slow pace (length_scale 1.12)."""
    # An interrupted request can leave a voice worker finishing on CPU. Allow
    # another request to return its caption while the worker remains occupied.
    if not _busy.acquire(blocking=False):
        return b""
    try:
        voice, config = _load_voice(model_path)
        if speed is not None:
            if not 0.5 <= speed <= 2.0:
                raise ValueError("Voice speed must be between 0.5 and 2.0.")
            config = replace(config, length_scale=round(1 / speed, 3))
        buffer = BytesIO()
        with wave.open(buffer, "wb") as output:
            voice.synthesize_wav(reply, output, syn_config=config)
        audio = buffer.getvalue()
        return audio if len(audio) > 44 else b""
    finally:
        _busy.release()
