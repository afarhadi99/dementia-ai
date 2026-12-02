"""Speak a current delivered reminder using only its approved wording."""

import os

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from . import profile_tts
from .household_store import HouseholdStore
from .households import HouseholdRoute
from .medications import read_delivered_speech


def _local_voice(wording: str) -> tuple[bytes, str] | None:
    voice = os.getenv("PIPER_VOICE_PATH", "").strip()
    if not voice:
        return None
    try:
        audio = profile_tts.synthesize(wording, voice)
    except (ImportError, RuntimeError, OSError, ValueError):
        return None  # The browser can use an on-device voice after revalidation.
    return (audio, "audio/wav") if audio else None


def create_reminder_audio_router(store: HouseholdStore) -> APIRouter:
    router = APIRouter(prefix="/api/household/medications/occurrences", route_class=HouseholdRoute)

    @router.post("/{occurrence_id}/audio")
    async def read_aloud(occurrence_id: str, request: Request):
        reminder = await run_in_threadpool(read_delivered_speech, store, request, occurrence_id)
        speech = getattr(request.app.state, "speech", None)
        if speech is not None and speech.tts_provider in {"elevenlabs", "modal"}:
            # The approved wording is spoken verbatim; nothing else about the schedule is sent.
            spoken = await speech.synthesize(reminder.wording)
        else:
            spoken = await run_in_threadpool(_local_voice, reminder.wording)
        if await run_in_threadpool(read_delivered_speech, store, request, occurrence_id) != reminder:
            raise HTTPException(409, "This reminder changed.")
        return Response(spoken[0], media_type=spoken[1]) if spoken else Response(status_code=204)

    return router
