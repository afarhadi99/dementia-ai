"""Modal synthesis and short-lived media URLs for authenticated phone turns."""

import asyncio
import os
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

MEDIA_TTL = 45
MAX_TICKETS = 32
MAX_WAV_BYTES = 4 * 1024 * 1024


@dataclass(frozen=True)
class Clip:
    audio: bytes
    allowed: Callable[[], bool]
    expires: float


class PhoneAudio:
    def __init__(self, url: str, key: str, secret: str, client: httpx.AsyncClient):
        self.url = url
        self.credentials = {"Modal-Key": key, "Modal-Secret": secret}
        self.client = client
        self.clips: dict[str, Clip] = {}

    @classmethod
    def from_environment(cls, client):
        url = os.getenv("MODAL_PHONE_TTS_URL", "").strip()
        if not url:
            return None
        parts = urlsplit(url)
        key = os.getenv("MODAL_PHONE_TTS_KEY") or os.getenv("MODAL_PROXY_TOKEN_ID")
        secret = os.getenv("MODAL_PHONE_TTS_SECRET") or os.getenv("MODAL_PROXY_TOKEN_SECRET")
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password or parts.fragment or not key or not secret:
            raise ValueError("Modal phone speech requires an HTTPS endpoint and a Modal proxy token.")
        return cls(url, key, secret, client)

    async def synthesize(self, text: str) -> bytes | None:
        try:
            async with asyncio.timeout(3), self.client.stream("POST", self.url, json={"text": text},
                                                               headers=self.credentials) as response:
                response.raise_for_status()
                if response.headers.get("content-type", "").split(";")[0] not in {"audio/wav", "audio/x-wav"}:
                    return None
                audio = bytearray()
                async for chunk in response.aiter_bytes():
                    audio.extend(chunk)
                    if len(audio) > MAX_WAV_BYTES:
                        return None
            if len(audio) > 44 and audio[:4] == b"RIFF" and audio[8:12] == b"WAVE":
                return bytes(audio)
        except (httpx.HTTPError, TimeoutError):
            return None
        return None

    def issue(self, audio: bytes, allowed: Callable[[], bool]) -> str | None:
        timestamp = monotonic()
        self.clips = {key: clip for key, clip in self.clips.items() if clip.expires > timestamp}
        if len(self.clips) >= MAX_TICKETS:
            return None
        ticket = secrets.token_urlsafe(32)
        self.clips[ticket] = Clip(audio, allowed, timestamp + MEDIA_TTL)
        asyncio.get_running_loop().call_later(MEDIA_TTL, self.clips_cleanup, ticket)
        return "/api/phone/audio/" + ticket

    def clips_cleanup(self, ticket: str):
        self.clips.pop(ticket, None)

    async def get(self, ticket: str) -> bytes | None:
        clip = self.clips.get(ticket)
        if clip is None or clip.expires <= monotonic() or not await run_in_threadpool(clip.allowed) or clip.expires <= monotonic():
            self.clips.pop(ticket, None)
            return None
        return clip.audio


def phone_audio_router() -> APIRouter:
    router = APIRouter()

    @router.get("/api/phone/audio/{ticket}", include_in_schema=False)
    async def audio(request: Request, ticket: str) -> Response:
        speech = getattr(request.app.state, "phone_audio", None)
        content = await speech.get(ticket) if speech else None
        headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
        if content is None:
            raise HTTPException(404, "Audio is unavailable.", headers=headers)
        return Response(content, media_type="audio/wav", headers=headers)

    return router
