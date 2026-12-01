"""Synthetic and Modal inference adapters for the shared turn service."""

import asyncio
import base64
import binascii
import json
import os
import re
from dataclasses import dataclass, field
from typing import Literal

import httpx
from pydantic import ValidationError

from .help_requests import help_kind, help_reply
from .profile_voice import VoicePerson
from .conversation import (
    MAX_TEXT_LENGTH,
    NO_SPEECH,
    TURN_UNAVAILABLE,
    AudioInput,
    ConversationError,
    Message,
    TurnResult,
    demo_reply,
)

MAX_MODAL_RESPONSE_BYTES = 8 * 1024 * 1024



# The fictional demo household offers one trusted contact. The web demo never dials it.
DEMO_CONTACTS = (VoicePerson("Maya", "granddaughter"),)

@dataclass(frozen=True)
class ModalSettings:
    turn_url: httpx.URL
    key: str = field(repr=False)
    secret: str = field(repr=False)

    @classmethod
    def from_environment(cls) -> "ModalSettings | None":
        url = os.getenv("MODAL_INFERENCE_URL", "").strip()
        key = os.getenv("MODAL_KEY", "").strip()
        secret = os.getenv("MODAL_SECRET", "").strip()
        if not any((url, key, secret)):
            return None
        if not all((url, key, secret)):
            raise RuntimeError("Set MODAL_INFERENCE_URL, MODAL_KEY and MODAL_SECRET together.")
        try:
            base_url = httpx.URL(url.rstrip("/"))
        except httpx.InvalidURL:
            raise RuntimeError("MODAL_INFERENCE_URL must be an HTTPS base URL.") from None
        if base_url.scheme != "https" or not base_url.host or base_url.userinfo or base_url.query or base_url.fragment:
            raise RuntimeError("MODAL_INFERENCE_URL must be an HTTPS base URL.")
        return cls(base_url.copy_with(path=f"{base_url.path.rstrip('/')}/turn"), key, secret)


class DemoProvider:
    mode: Literal["demo"] = "demo"

    def __init__(self, model_path: str = ""):
        self._model_path = model_path
        self.audio_input = bool(model_path)

    async def respond(self, utterance: str | AudioInput, history: list[Message]) -> TurnResult:
        if isinstance(utterance, AudioInput):
            if not self.audio_input:
                raise ConversationError(422, "Microphone input is unavailable in this demo. You can type your message.")
            try:
                from .local_speech import transcribe

                text = await asyncio.to_thread(transcribe, utterance.data, self._model_path)
            except ValueError:
                raise ConversationError(422, NO_SPEECH) from None
            except (ImportError, RuntimeError):
                raise ConversationError(503, "Microphone input is unavailable right now. You can type your message.") from None
            text = text.strip()
            if not text:
                raise ConversationError(422, NO_SPEECH)
            if len(text) > MAX_TEXT_LENGTH:
                raise ConversationError(422, "Please try a shorter message.")
        else:
            text = utterance
        if help_kind(text):
            return TurnResult(transcript=text, reply=help_reply(help_kind(text), DEMO_CONTACTS), audio_base64=None,
                              audio_type=None, action="contacts")
        return TurnResult(transcript=text, reply=demo_reply(text, history), audio_base64=None, audio_type=None)


class ModalProvider:
    mode: Literal["modal"] = "modal"
    audio_input = True

    def __init__(self, settings: ModalSettings, client: httpx.AsyncClient):
        self._settings = settings
        self._client = client

    async def respond(self, utterance: str | AudioInput, history: list[Message]) -> TurnResult:
        files = {"history": (None, json.dumps(history))}
        if isinstance(utterance, AudioInput):
            files["audio"] = ("speech", utterance.data, utterance.media_type)
        else:
            files["text"] = (None, utterance)

        try:
            async with self._client.stream(
                "POST",
                self._settings.turn_url,
                headers={"Modal-Key": self._settings.key, "Modal-Secret": self._settings.secret},
                files=files,
            ) as response:
                if response.status_code == 422 and isinstance(utterance, AudioInput):
                    raise ConversationError(422, NO_SPEECH)
                if response.status_code == 413:
                    raise ConversationError(413, "That recording is too large. Please try a shorter one.")
                response.raise_for_status()
                result_body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(result_body) + len(chunk) > MAX_MODAL_RESPONSE_BYTES:
                        raise ConversationError(502, TURN_UNAVAILABLE)
                    result_body.extend(chunk)

            result = TurnResult.model_validate_json(result_body)
            if result.audio_base64 is not None and result.audio_type is not None:
                if not re.fullmatch(r"audio/[A-Za-z0-9.+-]+", result.audio_type):
                    raise ConversationError(502, TURN_UNAVAILABLE)
                if not base64.b64decode(result.audio_base64, validate=True):
                    raise ConversationError(502, TURN_UNAVAILABLE)
            elif result.audio_base64 is not None or result.audio_type is not None:
                raise ConversationError(502, TURN_UNAVAILABLE)
            return result
        except httpx.TimeoutException:
            raise ConversationError(504, TURN_UNAVAILABLE) from None
        except (httpx.HTTPError, ValidationError, binascii.Error, ValueError):
            raise ConversationError(502, TURN_UNAVAILABLE) from None
