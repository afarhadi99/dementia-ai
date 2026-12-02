"""Speech-to-text and text-to-speech shared by the browser, phone, demo and reminder paths.

Audio and transcripts are processed in memory for the current request only: nothing here stores
or logs them. Logs carry provider names, HTTP status codes and exception type names only.

Providers come from `SpeechSettings`:
- TTS "elevenlabs": POST {base}/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128 -> audio/mpeg
- TTS "piper": local Piper voice (`profile_tts`) -> audio/wav
- STT "elevenlabs": POST {base}/v1/speech-to-text (multipart) -> JSON {"text": ...}
- STT "local": local faster-whisper model (`local_speech`)
- Modal: proxy-authenticated audio input and WAV synthesis
"""

import asyncio
import json
import logging
from urllib.parse import quote

import httpx

from . import local_speech, profile_tts
from .conversation import MAX_TEXT_LENGTH, NO_SPEECH, AudioInput, ConversationError
from .settings import SpeechSettings

logger = logging.getLogger(__name__)

MAX_TTS_TEXT_LENGTH = 1_000
MAX_TTS_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_STT_RESPONSE_BYTES = 1024 * 1024
ELEVENLABS_OUTPUT_FORMAT = "mp3_44100_128"
# A steadier delivery than the provider defaults (0.5 / 0.75) suits a calm, patient voice.
ELEVENLABS_STABILITY = 0.6
ELEVENLABS_SIMILARITY = 0.75

MIC_OFF = "Microphone input is unavailable. You can type your message."
MIC_UNAVAILABLE = "Microphone input is unavailable right now. You can type your message."
TOO_LONG = "Please try a shorter message."

# File extensions for the multipart upload. The provider detects the codec from the content.
_EXTENSIONS = {
    "audio/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/aac": "aac",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/flac": "flac",
    "video/webm": "webm",
    "video/mp4": "mp4",
}


class _ProviderFailure(Exception):
    """A provider answered with something unusable. Carries no transcript or audio."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _base_media_type(media_type: str) -> str:
    return media_type.split(";", 1)[0].strip().lower()


class SpeechService:
    def __init__(self, settings: SpeechSettings, client: httpx.AsyncClient | None = None):
        self._settings = settings
        self.tts_provider: str = settings.tts_provider
        self.stt_provider: str = settings.stt_provider
        self.audio_input: bool = settings.stt_provider != "none"
        uses_http = bool({"elevenlabs", "modal"} & {settings.tts_provider, settings.stt_provider})
        self._owns_client = client is None and uses_http
        if client is None and uses_http:
            client = httpx.AsyncClient(
                timeout=settings.timeout_seconds, trust_env=False, follow_redirects=False
            )
        self._client = client
        self._base = settings.elevenlabs_base_url.rstrip("/")

    # Speech-to-text

    async def transcribe(self, audio: AudioInput) -> str:
        provider = self.stt_provider
        if provider == "none":
            raise ConversationError(422, MIC_OFF)
        if not audio.data:
            raise ConversationError(422, NO_SPEECH)
        if provider == "local":
            text = await self._transcribe_local(audio)
        elif provider == "elevenlabs":
            text = await self._transcribe_elevenlabs(audio)
        elif provider == "modal":
            text = await self._transcribe_modal(audio)
        else:
            logger.warning("Unknown speech-to-text provider configured")
            raise ConversationError(503, MIC_UNAVAILABLE)
        text = text.strip()
        if not text:
            raise ConversationError(422, NO_SPEECH)
        if len(text) > MAX_TEXT_LENGTH:
            raise ConversationError(422, TOO_LONG)
        return text

    def _modal_headers(self) -> dict[str, str]:
        return {"Modal-Key": self._settings.modal_key, "Modal-Secret": self._settings.modal_secret}

    async def _transcribe_modal(self, audio: AudioInput) -> str:
        media_type = _base_media_type(audio.media_type) or "application/octet-stream"
        try:
            body = await self._post(
                self._settings.modal_stt_url, MAX_STT_RESPONSE_BYTES,
                headers={**self._modal_headers(), "Content-Type": media_type},
                content=audio.data,
            )
            payload = json.loads(body)
            transcript = payload.get("text") if isinstance(payload, dict) else None
            if not isinstance(transcript, str):
                raise _ProviderFailure("missing text")
            return transcript
        except (httpx.HTTPError, _ProviderFailure, ValueError) as error:
            logger.warning("Modal transcription failed (%s)", _describe(error))
            if isinstance(error, _ProviderFailure):
                if error.status == 413:
                    raise ConversationError(413, "Try a recording under one minute.") from None
                if error.status in {400, 415, 422}:
                    raise ConversationError(422, NO_SPEECH) from None
            raise ConversationError(503, MIC_UNAVAILABLE) from None

    async def _transcribe_local(self, audio: AudioInput) -> str:
        try:
            return await asyncio.to_thread(
                local_speech.transcribe, audio.data, self._settings.local_asr_path
            )
        except ValueError:
            raise ConversationError(422, NO_SPEECH) from None
        except (ImportError, RuntimeError) as error:
            logger.warning("Local transcription unavailable (%s)", type(error).__name__)
            raise ConversationError(503, MIC_UNAVAILABLE) from None

    async def _transcribe_elevenlabs(self, audio: AudioInput) -> str:
        media_type = _base_media_type(audio.media_type) or "application/octet-stream"
        filename = f"speech.{_EXTENSIONS.get(media_type, 'bin')}"
        data = {
            "model_id": self._settings.elevenlabs_stt_model,
            "language_code": "en",
            # Keep "(laughter)"-style annotations out of the text the companion answers.
            "tag_audio_events": "false",
        }
        try:
            body = await self._post(
                f"{self._base}/v1/speech-to-text",
                MAX_STT_RESPONSE_BYTES,
                data=data,
                files={"file": (filename, audio.data, media_type)},
            )
            result = json.loads(body)
            text = result.get("text") if isinstance(result, dict) else None
            if not isinstance(text, str):
                raise _ProviderFailure("missing text")
            return text
        except (httpx.HTTPError, _ProviderFailure, ValueError) as error:
            logger.warning("ElevenLabs transcription failed (%s)", _describe(error))
            # A clip that is too short or unreadable is rejected with 400/422: ask the person to try again.
            if isinstance(error, _ProviderFailure) and error.status in {400, 422}:
                raise ConversationError(422, NO_SPEECH) from None
            raise ConversationError(503, MIC_UNAVAILABLE) from None

    # Text-to-speech

    async def synthesize(self, text: str) -> tuple[bytes, str] | None:
        """Audio for `text`, or None. Never raises: the caption is always enough on its own."""
        try:
            text = (text or "").strip()
            if not text or len(text) > MAX_TTS_TEXT_LENGTH or self.tts_provider == "none":
                return None
            if self.tts_provider == "elevenlabs":
                return await self._synthesize_elevenlabs(text)
            if self.tts_provider == "piper":
                return await self._synthesize_piper(text)
            if self.tts_provider == "modal":
                return await self._synthesize_modal(text)
            logger.warning("Unknown text-to-speech provider configured")
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - optional voice; keep the caption.
            logger.warning("Speech synthesis failed (%s)", _describe(error))
        return None

    async def _synthesize_modal(self, text: str) -> tuple[bytes, str] | None:
        audio = await self._post(
            self._settings.modal_tts_url, MAX_TTS_RESPONSE_BYTES,
            headers={**self._modal_headers(), "accept": "audio/wav"}, json={"text": text}, expect_audio=True,
        )
        if len(audio) <= 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
            raise _ProviderFailure("invalid WAV audio")
        return audio, "audio/wav"

    async def _synthesize_piper(self, text: str) -> tuple[bytes, str] | None:
        audio = await asyncio.to_thread(
            profile_tts.synthesize, text, self._settings.piper_voice_path, self._settings.voice_speed
        )
        return (audio, "audio/wav") if audio else None

    async def _synthesize_elevenlabs(self, text: str) -> tuple[bytes, str] | None:
        voice_id = quote(self._settings.elevenlabs_voice_id, safe="")
        audio = await self._post(
            f"{self._base}/v1/text-to-speech/{voice_id}",
            MAX_TTS_RESPONSE_BYTES,
            params={"output_format": ELEVENLABS_OUTPUT_FORMAT},
            json={
                "text": text,
                "model_id": self._settings.elevenlabs_tts_model,
                "voice_settings": {
                    "stability": ELEVENLABS_STABILITY,
                    "similarity_boost": ELEVENLABS_SIMILARITY,
                    "speed": self._settings.voice_speed,
                },
            },
            expect_audio=True,
        )
        return (audio, "audio/mpeg") if audio else None

    # Shared HTTP

    async def _post(self, url: str, limit: int, *, expect_audio: bool = False,
                    headers: dict[str, str] | None = None, **kwargs) -> bytes:
        if self._client is None:
            raise _ProviderFailure("no HTTP client")
        if headers is None:
            headers = {"xi-api-key": self._settings.elevenlabs_api_key}
            if expect_audio:
                headers["accept"] = "audio/mpeg"
        async with self._client.stream("POST", url, headers=headers, **kwargs) as response:
            # Redirects are never followed: the key must only reach the configured host.
            if not response.is_success:
                raise _ProviderFailure(f"HTTP {response.status_code}", response.status_code)
            content_type = _base_media_type(response.headers.get("content-type", ""))
            if expect_audio and content_type and not (
                content_type.startswith("audio/") or content_type == "application/octet-stream"
            ):
                raise _ProviderFailure(f"unexpected content type {content_type}")
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > limit:
                raise _ProviderFailure("response too large")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > limit:
                    raise _ProviderFailure("response too large")
                body.extend(chunk)
        return bytes(body)

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()


def _describe(error: BaseException) -> str:
    # Our own failures carry only status codes or fixed text; others report the type name only.
    return str(error) if isinstance(error, _ProviderFailure) else type(error).__name__


def create_speech_service(settings: SpeechSettings) -> SpeechService:
    return SpeechService(settings)
