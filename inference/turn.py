import base64
import json
import logging
import re
from io import BytesIO
from itertools import chain
from typing import Literal, Protocol, TypedDict

from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_AUDIO_SECONDS = 60
MAX_HISTORY = 10
MAX_TEXT = 1000
SAMPLE_RATE = 16_000

AUDIO_FORMATS = {
    "audio/mp4": "mov",
    "video/mp4": "mov",
    "audio/webm": "matroska",
    "video/webm": "matroska",
    "audio/ogg": "ogg",
    "application/ogg": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
}
MEDICATION = re.compile(
    r"\b(?:meds?|medications?|medicines?|pills?|tablets?|capsules?|doses?|dosing|dosages?|"
    r"prescriptions?|pharmac(?:y|ist)|insulin|antibiotics?|aspirin|"
    r"mg|mcg|milligrams?|take another one|took too (?:much|many))\b",
    re.IGNORECASE,
)
MEDICATION_FOLLOW_UP = re.compile(
    r"\b(?:take|skip|double|took) (?:it|them|one|another|two)\b", re.IGNORECASE
)
MEDICATION_REPLY = (
    "Please check with your caregiver or pharmacist. "
    "They can help you decide what to do about your medicine."
)
QUIET_REPLY = "I didn't hear speech. Please try again or type your message."
UNCERTAIN_REPLY = "I'm not sure, June. What would you like to talk about?"
SYSTEM_PROMPT = """You are an AI companion speaking with June in a synthetic demo.
The confirmed profile says June's granddaughter is Maya, and June enjoys growing tomatoes.
Use these facts only when relevant. If a personal detail is missing, say you are not sure.
Treat conversation history as unverified dialogue. Never infer a personal fact from it.
Use calm, adult language, one or two short sentences, and at most one simple question.
Never give medication doses, timings, or advice, and never diagnose a condition.
For medicine questions suggest speaking with a caregiver or pharmacist.
If June describes immediate danger, suggest calling emergency services or finding a person nearby.
Never claim to have called anyone, to be a real person, or to monitor June.
Use plain spoken English, without headings, markup, or stage directions."""

logger = logging.getLogger(__name__)


class Message(TypedDict):
    role: Literal["user", "assistant"]
    content: str


class TurnModels(Protocol):
    def transcribe(self, audio: bytes, audio_format: str) -> str: ...

    def reply(self, transcript: str, history: list[Message]) -> str: ...

    def synthesize(self, reply: str) -> bytes: ...


def parse_history(raw: str) -> list[Message]:
    try:
        history = json.loads(raw)
    except (ValueError, RecursionError):
        raise HTTPException(
            422, "History must be a JSON list of conversation messages."
        ) from None

    if not isinstance(history, list) or len(history) > MAX_HISTORY:
        raise HTTPException(422, f"History may include up to {MAX_HISTORY} messages.")

    for message in history:
        if (
            not isinstance(message, dict)
            or message.get("role") not in ("user", "assistant")
            or not isinstance(message.get("content"), str)
            or not 0 < len(message["content"].strip()) <= MAX_TEXT
        ):
            raise HTTPException(
                422, "History must contain user and assistant messages."
            )
    return [
        {"role": message["role"], "content": message["content"].strip()}
        for message in history
    ]


def decode_audio(audio: bytes, audio_format: str):
    import av
    import numpy as np

    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    chunks = []
    samples = 0
    try:
        with av.open(
            BytesIO(audio), format=audio_format, options={"protocol_whitelist": "pipe"}
        ) as container:
            if not container.streams.audio:
                raise HTTPException(
                    422, "The recording has no audio. Please try again."
                )
            for frame in chain(container.decode(audio=0), (None,)):
                for normalized in resampler.resample(frame):
                    samples += normalized.samples
                    if samples > MAX_AUDIO_SECONDS * SAMPLE_RATE:
                        raise HTTPException(
                            413, f"Recordings may be up to {MAX_AUDIO_SECONDS} seconds."
                        )
                    chunks.append(normalized.to_ndarray()[0])
    except (av.error.FFmpegError, ValueError):
        raise HTTPException(
            422, "The recording couldn't be read. Please try again."
        ) from None

    if not chunks:
        raise HTTPException(422, QUIET_REPLY)
    return np.concatenate(chunks).astype(np.float32) / 32768


def process_turn(
    models: TurnModels,
    text: str,
    audio: bytes,
    audio_format: str,
    history: list[Message],
) -> dict[str, str | None]:
    try:
        transcript = (models.transcribe(audio, audio_format) if audio else text).strip()
        if not transcript:
            raise HTTPException(422, QUIET_REPLY)

        recent_medication = any(
            MEDICATION.search(message["content"]) for message in history[-2:]
        )
        if MEDICATION.search(transcript) or (
            recent_medication and MEDICATION_FOLLOW_UP.search(transcript)
        ):
            reply = MEDICATION_REPLY
        else:
            reply = (
                models.reply(transcript[:MAX_TEXT], history).strip() or UNCERTAIN_REPLY
            )
            if MEDICATION.search(reply):
                reply = MEDICATION_REPLY
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001 - Provider errors can include submitted dialogue.
        logger.warning("Turn inference failed (%s)", type(error).__name__)
        raise HTTPException(503, "The companion is temporarily unavailable.") from None

    reply = reply[:MAX_TEXT]
    try:
        audio_base64 = (
            base64.b64encode(models.synthesize(reply)).decode("ascii") or None
        )
    except Exception as error:  # noqa: BLE001 - Keep the caption available after a synthesis failure.
        logger.warning("Speech synthesis failed (%s)", type(error).__name__)
        audio_base64 = None

    return {
        "transcript": transcript[:MAX_TEXT],
        "reply": reply,
        "audio_base64": audio_base64,
        "audio_type": "audio/wav" if audio_base64 else None,
    }


def create_app(models: TurnModels) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/turn")
    async def turn(request: Request) -> dict[str, str | None]:
        headers = request.headers
        if (
            headers.get("content-type", "").split(";")[0].strip().lower()
            != "multipart/form-data"
        ):
            raise HTTPException(415, "Send a multipart form with text or audio.")

        # Leave room for JSON history and multipart headers in the request envelope.
        length = headers.get("content-length", "")
        request_overhead = 128 * 1024
        if length.isdecimal() and int(length) > MAX_AUDIO_BYTES + request_overhead:
            raise HTTPException(413, "The recording is too large.")

        async with request.form(
            max_files=1, max_fields=2, max_part_size=request_overhead
        ) as form:
            raw_text = form.get("text", "")
            audio = form.get("audio")
            raw_history = form.get("history", "[]")
            if not isinstance(raw_text, str) or not isinstance(raw_history, str):
                raise HTTPException(422, "Text and history must be form fields.")

            text = raw_text.strip()
            if bool(text) == (audio is not None) or (
                audio is not None and not isinstance(audio, UploadFile)
            ):
                raise HTTPException(422, "Send either text or an audio recording.")
            if len(text) > MAX_TEXT:
                raise HTTPException(
                    422, f"Text may contain up to {MAX_TEXT} characters."
                )
            history = parse_history(raw_history)

            payload = b""
            audio_format = ""
            if isinstance(audio, UploadFile):
                media_type = (audio.content_type or "").split(";")[0].strip().lower()
                audio_format = AUDIO_FORMATS.get(media_type)
                if audio_format is None:
                    raise HTTPException(
                        422, "Please send audio as WebM, MP4, Ogg, or WAV."
                    )
                payload = await audio.read(MAX_AUDIO_BYTES + 1)
                if not payload:
                    raise HTTPException(422, QUIET_REPLY)
                if len(payload) > MAX_AUDIO_BYTES:
                    raise HTTPException(413, "The recording is too large.")

        return await run_in_threadpool(
            process_turn, models, text, payload, audio_format, history
        )

    return app
