"""Speak a current delivered reminder using only its approved wording and the local voice."""

import os

from fastapi import APIRouter, HTTPException, Request, Response

from . import profile_tts
from .household_store import HouseholdStore
from .households import HouseholdRoute
from .medications import read_delivered_speech


def create_reminder_audio_router(store: HouseholdStore) -> APIRouter:
    router = APIRouter(prefix="/api/household/medications/occurrences", route_class=HouseholdRoute)

    @router.post("/{occurrence_id}/audio")
    def read_aloud(occurrence_id: str, request: Request):
        reminder = read_delivered_speech(store, request, occurrence_id)
        audio = b""
        voice = os.getenv("PIPER_VOICE_PATH", "").strip()
        if voice:
            try:
                audio = profile_tts.synthesize(reminder.wording, voice)
            except (ImportError, RuntimeError, OSError, ValueError):
                pass  # The browser can use an on-device voice after revalidation.
        if read_delivered_speech(store, request, occurrence_id) != reminder:
            raise HTTPException(409, "This reminder changed.")
        return Response(audio, media_type="audio/wav") if audio else Response(status_code=204)

    return router
