"""Operator configuration read from environment variables. `.env.example` documents every variable.

Providers resolve automatically: a service is used when its credentials are present, and each one
can be forced or turned off with its *_PROVIDER variable. Secrets never appear in reprs or in
`describe()`, which /health reports.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

LLMProvider = Literal["none", "modal"]
TTSProvider = Literal["none", "elevenlabs", "piper", "modal"]
STTProvider = Literal["none", "elevenlabs", "local", "modal"]
EmbeddingProvider = Literal["none", "atlas", "voyage", "local"]

DEFAULT_LLM_MODEL = "deepseek-ai/DeepSeek-V4.1-Flash"
DEFAULT_ELEVENLABS_TTS_MODEL = "eleven_flash_v2_5"
DEFAULT_ELEVENLABS_STT_MODEL = "scribe_v2"
DEFAULT_ELEVENLABS_BASE_URL = "https://api.elevenlabs.io"
DEFAULT_VOYAGE_MODEL = "voyage-4-lite"
DEFAULT_VOYAGE_BASE_URL = "https://api.voyageai.com"
DEFAULT_LOCAL_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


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


def _speech_endpoint(env: Mapping[str, str], name: str) -> str:
    value = _text(env, name)
    if value:
        try:
            parts = urlsplit(value)
            valid = parts.scheme == "https" and parts.hostname and not (
                parts.username or parts.password or parts.query or parts.fragment
            )
        except ValueError:
            valid = False
        if not valid:
            raise ConfigurationError(f"{name} must be an HTTPS endpoint URL.")
    return value


@dataclass(frozen=True)
class LLMSettings:
    """Open conversation turns. Rule-based replies (help, medicine, confirmed facts, memory
    commands) always run first; the model only answers what those rules cannot.

    The model is a Modal Model API (OpenAI-compatible chat completions) authenticated with a
    Modal proxy token.
    """

    provider: LLMProvider = "none"
    model: str = DEFAULT_LLM_MODEL
    max_tokens: int = 1024
    timeout_seconds: float = 12.0
    # Unset sends no reasoning_effort: DeepSeek then answers directly, which measured fastest
    # for one-sentence companion turns. "low" | "medium" | "high" turn reasoning on.
    reasoning_effort: str = ""
    base_url: str = ""
    proxy_token_id: str = field(default="", repr=False)
    proxy_token_secret: str = field(default="", repr=False)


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
    modal_stt_url: str = ""
    modal_tts_url: str = ""
    modal_key: str = field(default="", repr=False)
    modal_secret: str = field(default="", repr=False)


@dataclass(frozen=True)
class EmbeddingSettings:
    """Meaning-based recall of the person's own notes. Without a provider, recall stays keyword-only.

    The thresholds are uncalibrated defaults; run scripts/eval_memory_recall.py with the chosen
    provider and set them from its report before relying on semantic recall.
    """

    provider: EmbeddingProvider = "none"
    voyage_api_key: str = field(default="", repr=False)
    voyage_model: str = DEFAULT_VOYAGE_MODEL
    voyage_base_url: str = DEFAULT_VOYAGE_BASE_URL
    local_model: str = DEFAULT_LOCAL_EMBEDDING_MODEL
    atlas_index: str = "daylily_memory_v1"
    timeout_seconds: float = 4.0
    semantic_weight: float = 0.6
    min_score: float = 0.5
    margin: float = 0.08
    # Cosine similarity at or below this counts as unrelated. Short texts score well above zero
    # with most models, so calibrate it per model.
    semantic_floor: float = 0.2

    @property
    def model_id(self) -> str:
        """Stored beside each vector so a change of provider or model re-embeds notes."""
        if self.provider == "atlas":
            return "atlas:voyage-4"
        if self.provider == "voyage":
            return f"voyage:{self.voyage_model}"
        if self.provider == "local":
            return f"local:{self.local_model}"
        return ""


@dataclass(frozen=True)
class Settings:
    llm: LLMSettings
    speech: SpeechSettings
    embeddings: EmbeddingSettings = field(default_factory=EmbeddingSettings)

    def describe(self) -> dict:
        """A secret-free summary for /health and startup logs."""
        return {
            "llm": {"provider": self.llm.provider, "model": self.llm.model if self.llm.provider != "none" else None},
            "speech": {"tts": self.speech.tts_provider, "stt": self.speech.stt_provider,
                       "voice_speed": self.speech.voice_speed},
            "memory_recall": {"embeddings": self.embeddings.provider,
                              "model": self.embeddings.model_id or None},
        }


def _reasoning_effort(env: Mapping[str, str]) -> str:
    value = _text(env, "LLM_REASONING_EFFORT").lower()
    if value not in ("", "low", "medium", "high"):
        raise ConfigurationError("LLM_REASONING_EFFORT must be low, medium or high (or unset).")
    return value


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env

    llm_choice = _choice(env, "LLM_PROVIDER", ("auto", "none", "modal"))
    llm_url = _text(env, "MODAL_LLM_URL").rstrip("/")
    token_id = _text(env, "MODAL_PROXY_TOKEN_ID")
    token_secret = _text(env, "MODAL_PROXY_TOKEN_SECRET")
    configured = bool(llm_url and token_id and token_secret)
    if llm_choice == "modal" and not configured:
        raise ConfigurationError(
            "LLM_PROVIDER=modal needs MODAL_LLM_URL, MODAL_PROXY_TOKEN_ID and MODAL_PROXY_TOKEN_SECRET.")
    if llm_choice == "auto" and any((llm_url, token_id, token_secret)) and not configured:
        raise ConfigurationError("Set MODAL_LLM_URL, MODAL_PROXY_TOKEN_ID and MODAL_PROXY_TOKEN_SECRET together.")
    if llm_url and not llm_url.startswith("https://"):
        raise ConfigurationError("MODAL_LLM_URL must be the HTTPS service URL of the Modal Model API.")
    llm = LLMSettings(
        provider="modal" if configured and llm_choice != "none" else "none",
        model=_text(env, "LLM_MODEL", DEFAULT_LLM_MODEL),
        max_tokens=int(_number(env, "LLM_MAX_TOKENS", 1024, 64, 16000)),
        timeout_seconds=_number(env, "LLM_TIMEOUT_SECONDS", 12.0, 1.0, 60.0),
        reasoning_effort=_reasoning_effort(env),
        base_url=llm_url,
        proxy_token_id=token_id,
        proxy_token_secret=token_secret,
    )

    eleven_key = _text(env, "ELEVENLABS_API_KEY")
    eleven_voice = _text(env, "ELEVENLABS_VOICE_ID")
    piper = _text(env, "PIPER_VOICE_PATH")
    local_asr = _text(env, "DEMO_ASR_PATH") or _text(env, "LOCAL_ASR_PATH")
    modal_stt = _speech_endpoint(env, "MODAL_STT_URL")
    modal_tts = _speech_endpoint(env, "MODAL_TTS_URL")
    speech_key = _text(env, "MODAL_SPEECH_KEY")
    speech_secret = _text(env, "MODAL_SPEECH_SECRET")
    if not (speech_key or speech_secret):
        speech_key, speech_secret = token_id, token_secret

    tts_choice = _choice(env, "TTS_PROVIDER", ("auto", "none", "elevenlabs", "piper", "modal"))
    if tts_choice == "auto":
        tts_choice = "modal" if modal_tts else ("elevenlabs" if eleven_key and eleven_voice else "piper" if piper else "none")
    if tts_choice == "elevenlabs" and not (eleven_key and eleven_voice):
        raise ConfigurationError("TTS_PROVIDER=elevenlabs needs ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID.")
    if tts_choice == "piper" and not piper:
        raise ConfigurationError("TTS_PROVIDER=piper needs PIPER_VOICE_PATH.")

    stt_choice = _choice(env, "STT_PROVIDER", ("auto", "none", "elevenlabs", "local", "modal"))
    if stt_choice == "auto":
        stt_choice = "modal" if modal_stt else ("elevenlabs" if eleven_key else "local" if local_asr else "none")
    if stt_choice == "elevenlabs" and not eleven_key:
        raise ConfigurationError("STT_PROVIDER=elevenlabs needs ELEVENLABS_API_KEY.")
    if stt_choice == "local" and not local_asr:
        raise ConfigurationError("STT_PROVIDER=local needs DEMO_ASR_PATH (a local faster-whisper model folder).")
    for provider, endpoint, name in ((stt_choice, modal_stt, "MODAL_STT_URL"), (tts_choice, modal_tts, "MODAL_TTS_URL")):
        if provider == "modal" and not (endpoint and speech_key and speech_secret):
            raise ConfigurationError(f"Modal speech needs {name} and Modal proxy credentials.")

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
        modal_stt_url=modal_stt,
        modal_tts_url=modal_tts,
        modal_key=speech_key,
        modal_secret=speech_secret,
    )
    voyage_key = _text(env, "VOYAGE_API_KEY")
    embed_choice = _choice(env, "EMBEDDINGS_PROVIDER", ("auto", "none", "atlas", "voyage", "local"))
    if embed_choice == "auto":
        embed_choice = "voyage" if voyage_key else "none"
    if embed_choice == "voyage" and not voyage_key:
        raise ConfigurationError("EMBEDDINGS_PROVIDER=voyage needs VOYAGE_API_KEY.")
    voyage_base = _text(env, "VOYAGE_BASE_URL", DEFAULT_VOYAGE_BASE_URL).rstrip("/")
    if not voyage_base.startswith("https://"):
        raise ConfigurationError("VOYAGE_BASE_URL must be an HTTPS URL.")
    embeddings = EmbeddingSettings(
        provider=embed_choice,  # type: ignore[arg-type]
        atlas_index=_text(env, "ATLAS_MEMORY_INDEX", "daylily_memory_v1"),
        voyage_api_key=voyage_key,
        voyage_model=_text(env, "VOYAGE_MODEL", DEFAULT_VOYAGE_MODEL),
        voyage_base_url=voyage_base,
        local_model=_text(env, "LOCAL_EMBEDDING_MODEL", DEFAULT_LOCAL_EMBEDDING_MODEL),
        timeout_seconds=_number(env, "EMBEDDINGS_TIMEOUT_SECONDS", 4.0, 0.5, 30.0),
        semantic_weight=_number(env, "MEMORY_SEMANTIC_WEIGHT", 0.8 if embed_choice == "atlas" else 0.6, 0.0, 1.0),
        min_score=_number(env, "MEMORY_MIN_SCORE", 0.5, 0.0, 1.0),
        margin=_number(env, "MEMORY_SCORE_MARGIN", 0.08, 0.0, 0.5),
        semantic_floor=_number(env, "MEMORY_SEMANTIC_FLOOR", 0.2, 0.0, 0.95),
    )
    return Settings(llm=llm, speech=speech, embeddings=embeddings)
