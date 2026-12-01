"""Channel-independent conversation turns and ephemeral session memory."""

import asyncio
import re
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Annotated, Literal, Protocol, TypedDict

from pydantic import BaseModel, StringConstraints

MAX_TEXT_LENGTH = 1_000
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_HISTORY_MESSAGES = 10
MAX_SESSIONS = 128
MAX_ACTIVE_TURNS = 8
SESSION_IDLE_SECONDS = 15 * 60
SESSION_LIFETIME_SECONDS = 60 * 60
TURN_TIMEOUT_SECONDS = 75

TurnText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT_LENGTH)
]
SESSION_ENDED = "This conversation has ended. Start a new one when you are ready."
TURN_UNAVAILABLE = "I couldn’t answer just now. Please try again in a moment."
NO_SPEECH = "I didn’t hear speech. Please try again or type your message."


class Message(TypedDict):
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class AudioInput:
    data: bytes
    media_type: str


class TurnResult(BaseModel):
    transcript: TurnText
    reply: TurnText
    audio_base64: str | None
    audio_type: str | None
    # "contacts" asks the screen to offer the household's trusted contacts (see help_requests.py).
    action: Literal["contacts"] | None = None


class ConversationError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class TurnProvider(Protocol):
    mode: Literal["demo", "modal", "household"]
    audio_input: bool

    async def respond(self, utterance: str | AudioInput, history: list[Message]) -> TurnResult:
        ...


@dataclass
class Session:
    created_at: float
    last_activity: float
    owner: str | None = None
    profile_version: str | None = None
    history: deque[Message] = field(default_factory=lambda: deque(maxlen=MAX_HISTORY_MESSAGES))
    pending: asyncio.Task[TurnResult] | None = None
    closed: bool = False

    def expired(self, now: float) -> bool:
        return (
            now >= self.last_activity + SESSION_IDLE_SECONDS
            or now >= self.created_at + SESSION_LIFETIME_SECONDS
        )


class ConversationService:
    def __init__(self, provider: TurnProvider):
        self.provider = provider
        self._sessions: dict[str, Session] = {}
        self._active_turns = 0

    def start_session(self, *, owner: str | None = None, profile_version: str | None = None) -> str:
        self.expire_sessions()
        if len(self._sessions) >= MAX_SESSIONS:
            raise ConversationError(503, "The companion is busy. Please try again in a moment.")

        session_id = secrets.token_urlsafe(32)
        now = time.monotonic()
        self._sessions[session_id] = Session(now, now, owner, profile_version)
        return session_id

    def end_session(self, session_id: str, *, owner: str | None = None) -> None:
        session = self._sessions.get(session_id)
        if session is None or session.owner != owner:
            return
        self._discard(session_id, session)

    def _discard(self, session_id: str, session: Session) -> None:
        del self._sessions[session_id]
        session.closed = True
        session.history.clear()
        if session.pending is not None:
            session.pending.cancel()

    def expire_sessions(self) -> None:
        now = time.monotonic()
        expired_ids = [session_id for session_id, session in self._sessions.items() if session.expired(now)]
        for session_id in expired_ids:
            self._discard(session_id, self._sessions[session_id])

    async def close(self) -> None:
        pending = [session.pending for session in self._sessions.values() if session.pending is not None]
        for session_id in list(self._sessions):
            self._discard(session_id, self._sessions[session_id])
        await asyncio.gather(*pending, return_exceptions=True)

    async def turn(
        self, session_id: str, utterance: str | AudioInput, *, owner: str | None = None,
        profile_version: str | None = None, provider: TurnProvider | None = None,
    ) -> TurnResult:
        self.expire_sessions()
        session = self._sessions.get(session_id)
        if session is None or session.owner != owner:
            raise ConversationError(404, SESSION_ENDED)
        if session.profile_version != profile_version:
            self._discard(session_id, session)
            raise ConversationError(410, "Your shared profile changed. Please start a new conversation.")
        if session.pending is not None:
            raise ConversationError(409, "A reply is already on the way. Please wait a moment.")
        if self._active_turns >= MAX_ACTIVE_TURNS:
            raise ConversationError(503, "The companion is busy. Please try again in a moment.")

        session.pending = asyncio.current_task()
        session.last_activity = time.monotonic()
        self._active_turns += 1
        try:
            async with asyncio.timeout(TURN_TIMEOUT_SECONDS):
                result = await (provider or self.provider).respond(utterance, list(session.history))
            if session.closed or session.expired(time.monotonic()):
                raise ConversationError(404, SESSION_ENDED)

            session.history.extend([
                {"role": "user", "content": result.transcript},
                {"role": "assistant", "content": result.reply},
            ])
            session.last_activity = time.monotonic()
            return result
        except TimeoutError:
            raise ConversationError(504, TURN_UNAVAILABLE) from None
        except asyncio.CancelledError:
            if session.closed:
                raise ConversationError(404, SESSION_ENDED) from None
            raise
        finally:
            session.pending = None
            self._active_turns -= 1


def demo_reply(text: str, history: list[Message]) -> str:
    """Answer using the confirmed synthetic profile and the current session."""
    normalized = text.casefold().replace("’", "'").replace("who's ", "who is ").replace("what's ", "what is ")
    query = " ".join(re.findall(r"[\w']+", normalized))
    words = set(query.split())
    if words & {"medicine", "medication", "pill", "pills", "dose", "dosage"}:
        return "Please check with your caregiver or pharmacist. They can help you decide what to do about your medicine."
    if query in {"repeat", "say that again", "can you repeat that", "repeat that", "please repeat that"}:
        return history[-1]["content"] if history else "We can start whenever you’re ready."
    if any(phrase in query for phrase in ("my name", "who am i", "what do you call me")):
        return "Your name is June."
    if any(phrase in query for phrase in ("who are you", "your name", "are you an ai")):
        return "I’m your AI companion. I’m here to chat with you."
    if any(phrase in query for phrase in (
        "what were we talking about", "what were you saying", "what did we talk about", "what did you say",
    )):
        if not history:
            return "We’ve just started talking."
        return history[-1]["content"]

    if any(phrase in query for phrase in ("my granddaughter's name", "who is my granddaughter", "do i have a granddaughter")):
        return "Maya is your granddaughter."
    if "maya" in words and (
        words & {"granddaughter", "daughter", "sister", "mother", "grandmother"}
        or query in {"maya", "who is maya", "tell me about maya", "do you know maya"}
    ):
        return "Maya is your granddaughter."
    if words & {"gardening", "garden", "tomato", "tomatoes", "grow", "plant"}:
        if not (words & {"her", "she", "maya", "when", "where"}):
            return "You like growing tomatoes in your garden, June."
    if any(phrase in query for phrase in ("what kind", "what do i like to", "what did i grow")):
        if history and "tomatoes in your garden" in history[-1]["content"]:
            return "Tomatoes, June."

    if query in {"hello", "hi", "hey", "good morning", "good afternoon", "good evening"}:
        return "Hello, June. Would you like to talk about your garden?"
    if words & {"thank", "thanks"}:
        return "You’re welcome, June."
    return "I’m not sure about that, June. We could talk about your garden or Maya."
