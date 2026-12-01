"""Operator configuration read from environment variables. `.env.example` documents every variable.

Providers resolve automatically: a service is used when its credentials are present, and each one
can be forced or turned off with its *_PROVIDER variable. Secrets never appear in reprs or in
`describe()`, which /health reports.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

LLMProvider = Literal["none", "anthropic"]
TTSProvider = Literal["none", "elevenlabs", "piper"]
STTProvider = Literal["none", "elevenlabs", "local"]

DEFAULT_LLM_MODEL = "claude-opus-5-5"
DEFAULT_ELEVENLABS_TTS_MODEL = "eleven_flash_v2_5"
DEFAULT_ELEVENLABS_STT_MODEL = "scribe_v2"
DEFAULT_ELEVENLABS_BASE_URL = "https://api.elevenlabs.io"


class ConfigurationError(RuntimeError):
    """A variable is set to a value the gateway cannot use. Raised at startup."""


def _text(env: Mapping[str, str], name: str, default: str = "") -> str:
    return env.get(name, "").strip() or default


def _choice(env: Mapping[str, str], name: str, allowed: tuple[str, ...]) -> str:
    value = _text(env, name, "auto").lower()
    if value not in allowed:
        raise ConfigurationError(f"{name} must be one of: {', '.join(allowed)}.")
    return value


def _number(env: Mapping[str, str], name: str, default: float, low: float, high: float) -> float:
    raw = _text(env, name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ConfigurationError(f"{name} must be a number.") from None
    if not low <= value <= high:
        raise ConfigurationError(f"{name} must be between {low} and {high}.")
    return value


@dataclass(frozen=True)
class LLMSettings:
    """Open conversation turns. Rule-based replies (help, medicine, confirmed facts, memory
    commands) always run first; the model only answers what those rules cannot."""

    provider: LLMProvider = "none"
    model: str = DEFAULT_LLM_MODEL
    effort: Literal["low", "medium", "high"] = "low"
    max_tokens: int = 2048
    timeout_seconds: float = 12.0
    # The Anthropic SDK reads ANTHROPIC_API_KEY (or another credential source) itself.
    base_url: str = ""


@dataclass(frozen=True)
class SpeechSettings:
    tts_provider: TTSProvider = "none"
    stt_provider: STTProvider = "none"
    elevenlabs_api_key: str = field(default="", repr=False)
    elevenlabs_voice_id: str = ""
    elevenlabs_tts_model: str = DEFAULT_ELEVENLABS_TTS_MODEL
    elevenlabs_stt_model: str = DEFAULT_ELEVENLABS_STT_MODEL
    elevenlabs_base_url: str = DEFAULT_ELEVENLABS_BASE_URL
    piper_voice_path: str = ""
    local_asr_path: str = ""
    # 1.0 is the provider's normal pace. The plan asks for a slower, adjustable voice.
    voice_speed: float = 0.9
    timeout_seconds: float = 15.0


@dataclass(frozen=True)
class Settings:
    llm: LLMSettings
    speech: SpeechSettings

    def describe(self) -> dict:
        """A secret-free summary for /health and startup logs."""
        return {
            "llm": {"provider": self.llm.provider, "model": self.llm.model if self.llm.provider != "none" else None},
            "speech": {"tts": self.speech.tts_provider, "stt": self.speech.stt_provider,
                       "voice_speed": self.speech.voice_speed},
        }


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env

    llm_choice = _choice(env, "LLM_PROVIDER", ("auto", "none", "anthropic"))
    has_anthropic_credential = any(_text(env, name) for name in (
        "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "ANTHROPIC_FEDERATION_RULE_ID",
    ))
    llm_provider: LLMProvider = (
        "anthropic" if llm_choice == "anthropic" or (llm_choice == "auto" and has_anthropic_credential) else "none"
    )
    effort = _text(env, "LLM_EFFORT", "low").lower()
    if effort not in ("low", "medium", "high"):
        raise ConfigurationError("LLM_EFFORT must be low, medium or high.")
    llm = LLMSettings(
        provider=llm_provider,
        model=_text(env, "LLM_MODEL", DEFAULT_LLM_MODEL),
        effort=effort,  # type: ignore[arg-type]
        max_tokens=int(_number(env, "LLM_MAX_TOKENS", 2048, 256, 16000)),
        timeout_seconds=_number(env, "LLM_TIMEOUT_SECONDS", 12.0, 1.0, 60.0),
        base_url=_text(env, "ANTHROPIC_BASE_URL"),
    )

    eleven_key = _text(env, "ELEVENLABS_API_KEY")
    eleven_voice = _text(env, "ELEVENLABS_VOICE_ID")
    piper = _text(env, "PIPER_VOICE_PATH")
    local_asr = _text(env, "DEMO_ASR_PATH") or _text(env, "LOCAL_ASR_PATH")

    tts_choice = _choice(env, "TTS_PROVIDER", ("auto", "none", "elevenlabs", "piper"))
    if tts_choice == "auto":
        tts_choice = "elevenlabs" if eleven_key and eleven_voice else "piper" if piper else "none"
    if tts_choice == "elevenlabs" and not (eleven_key and eleven_voice):
        raise ConfigurationError("TTS_PROVIDER=elevenlabs needs ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID.")
    if tts_choice == "piper" and not piper:
        raise ConfigurationError("TTS_PROVIDER=piper needs PIPER_VOICE_PATH.")

    stt_choice = _choice(env, "STT_PROVIDER", ("auto", "none", "elevenlabs", "local"))
    if stt_choice == "auto":
        stt_choice = "elevenlabs" if eleven_key else "local" if local_asr else "none"
    if stt_choice == "elevenlabs" and not eleven_key:
        raise ConfigurationError("STT_PROVIDER=elevenlabs needs ELEVENLABS_API_KEY.")
    if stt_choice == "local" and not local_asr:
        raise ConfigurationError("STT_PROVIDER=local needs DEMO_ASR_PATH (a local faster-whisper model folder).")

    base_url = _text(env, "ELEVENLABS_BASE_URL", DEFAULT_ELEVENLABS_BASE_URL).rstrip("/")
    if not base_url.startswith("https://"):
        raise ConfigurationError("ELEVENLABS_BASE_URL must be an HTTPS URL.")

    speech = SpeechSettings(
        tts_provider=tts_choice,  # type: ignore[arg-type]
        stt_provider=stt_choice,  # type: ignore[arg-type]
        elevenlabs_api_key=eleven_key,
        elevenlabs_voice_id=eleven_voice,
        elevenlabs_tts_model=_text(env, "ELEVENLABS_TTS_MODEL", DEFAULT_ELEVENLABS_TTS_MODEL),
        elevenlabs_stt_model=_text(env, "ELEVENLABS_STT_MODEL", DEFAULT_ELEVENLABS_STT_MODEL),
        elevenlabs_base_url=base_url,
        piper_voice_path=piper,
        local_asr_path=local_asr,
        voice_speed=_number(env, "VOICE_SPEED", 0.9, 0.7, 1.2),
        timeout_seconds=_number(env, "SPEECH_TIMEOUT_SECONDS", 15.0, 1.0, 60.0),
    )
    return Settings(llm=llm, speech=speech)
