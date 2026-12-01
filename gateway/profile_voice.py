"""Local conversation using the companion's currently shared profile."""

import asyncio
import base64
import logging
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from .conversation import (
    MAX_TEXT_LENGTH,
    NO_SPEECH,
    AudioInput,
    ConversationError,
    Message,
    TurnProvider,
    TurnResult,
)

MEDICATION_REPLY = (
    "Please check with your caregiver or pharmacist. "
    "They can help you decide what to do about your medicine."
)
MEDICATION = re.compile(
    r"\b(?:meds?|medicines?|medications?|pills?|capsules?|tablets?|doses?|dosages?|"
    r"dosing|prescriptions?|pharmacist|insulin|antibiotics?|aspirin|(?:\d+\s*)?(?:mg|mcg)|"
    r"milligrams?|take another|took too (?:much|many))\b"
)
MEDICATION_FOLLOW_UP = re.compile(r"\b(?:take|skip|double|took) (?:it|them|one|two)\b")
GREETINGS = {
    "hello",
    "hi",
    "hey",
    "hello there",
    "hi there",
    "good morning",
    "good afternoon",
    "good evening",
}
NAME_QUESTIONS = {
    "what is my name",
    "who am i",
    "do you know my name",
    "what do you call me",
}
AI_QUESTIONS = {"who are you", "what is your name", "are you an ai", "are you a person"}
PERSON_QUESTION = re.compile(
    r"(?:who is|(?:(?:can|could) you )?tell me about|do you know) (.+)"
)
RELATIONSHIP_QUESTION = re.compile(
    r"(?:(?:who is|tell me about|what is the name of) my (.+)|what is my (.+)'s name|do i have an? (.+))"
)

logger = logging.getLogger(__name__)
MemoryReply = Callable[[str, list[Message], str], str]


@dataclass(frozen=True, slots=True)
class VoicePerson:
    name: str
    relationship: str


@dataclass(frozen=True, slots=True)
class VoiceProfile:
    """Only confirmed details currently authorized for this conversation."""

    preferred_name: str
    people: tuple[VoicePerson, ...] = ()
    form_of_address: str = ""


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    text = re.sub(r"\b(who|what)'s\b", r"\1 is", text)
    return " ".join(re.findall(r"[^\W_]+(?:'[^\W_]+)*", text))


def _find_person(query: str, people: tuple[VoicePerson, ...]) -> VoicePerson | None:
    name_question = PERSON_QUESTION.fullmatch(query)
    if name_question:
        name = name_question[1]
        matches = [person for person in people if _normalize(person.name) == name]
        if not matches and " " not in name:
            # A first name is enough only when it identifies one shared entry.
            matches = [
                person
                for person in people
                if _normalize(person.name).split()[:1] == [name]
            ]
        if matches:
            return matches[0] if len(matches) == 1 else None

    relationship_question = RELATIONSHIP_QUESTION.fullmatch(query)
    if relationship_question:
        relationship = next(
            match for match in relationship_question.groups() if match is not None
        )
        matches = [
            person
            for person in people
            if _normalize(person.relationship) == relationship
        ]
        if len(matches) == 1:
            return matches[0]
    return None


def profile_reply(text: str, profile: VoiceProfile, history: list[Message]) -> str:
    query = _normalize(text)
    recent_medication = any(
        MEDICATION.search(_normalize(message["content"])) for message in history[-2:]
    )
    if MEDICATION.search(query) or (
        recent_medication and MEDICATION_FOLLOW_UP.search(query)
    ):
        return MEDICATION_REPLY

    address = profile.form_of_address.strip() or profile.preferred_name
    if query in GREETINGS:
        return f"Hello, {address}. I’m your AI companion."
    if query in AI_QUESTIONS:
        return "I’m your AI companion. I’m here to chat with you."
    if query in NAME_QUESTIONS:
        return f"I know you as {profile.preferred_name}."
    if query in {"thank you", "thanks"}:
        return f"You’re welcome, {address}."

    person = _find_person(query, profile.people)
    if person:
        return f"{person.name} is your {person.relationship}."

    return f"I’m not sure about that, {address}. What would you like to talk about?"


class ProfileVoiceProvider:
    """Process typed or recorded turns with optional local speech models."""

    def __init__(self, *, asr_path: str = "", voice_path: str = ""):
        self._asr_path = asr_path
        self._voice_path = voice_path
        self.audio_input = bool(asr_path)

    def for_profile(self, profile: VoiceProfile, memory_reply: MemoryReply | None = None) -> TurnProvider:
        return _BoundProfileVoiceProvider(self, profile, self.audio_input, memory_reply)

    async def respond(
        self,
        utterance: str | AudioInput,
        history: list[Message],
        *,
        profile: VoiceProfile | Callable[[], VoiceProfile],
        memory_reply: MemoryReply | None = None,
    ) -> TurnResult:
        if isinstance(utterance, AudioInput):
            if not self.audio_input:
                raise ConversationError(
                    422, "Microphone input is unavailable. You can type your message."
                )
            from .local_speech import transcribe

            try:
                transcript = (
                    await asyncio.to_thread(transcribe, utterance.data, self._asr_path)
                ).strip()
            except ValueError:
                raise ConversationError(422, NO_SPEECH) from None
            except (ImportError, RuntimeError):
                raise ConversationError(
                    503,
                    "Microphone input is unavailable right now. You can type your message.",
                ) from None
            if not transcript:
                raise ConversationError(422, NO_SPEECH)
            if len(transcript) > MAX_TEXT_LENGTH:
                raise ConversationError(422, "Please try a shorter message.")
        else:
            transcript = utterance

        current_profile = profile() if callable(profile) else profile
        reply = profile_reply(transcript, current_profile, history)
        if memory_reply:
            reply = await asyncio.to_thread(memory_reply, transcript, history, reply)
        audio = b""
        if self._voice_path:
            from .profile_tts import synthesize

            try:
                audio = await asyncio.to_thread(synthesize, reply, self._voice_path)
            except Exception as error:  # noqa: BLE001 - Keep the caption when the optional voice fails.
                logger.warning(
                    "Local voice synthesis failed (%s)", type(error).__name__
                )

        return TurnResult(
            transcript=transcript,
            reply=reply,
            audio_base64=base64.b64encode(audio).decode("ascii") if audio else None,
            audio_type="audio/wav" if audio else None,
        )


@dataclass(frozen=True, slots=True)
class _BoundProfileVoiceProvider:
    provider: ProfileVoiceProvider
    profile: VoiceProfile
    audio_input: bool
    memory_reply: MemoryReply | None = None
    mode: Literal["household"] = "household"

    async def respond(
        self, utterance: str | AudioInput, history: list[Message]
    ) -> TurnResult:
        return await self.provider.respond(utterance, history, profile=self.profile, memory_reply=self.memory_reply)
