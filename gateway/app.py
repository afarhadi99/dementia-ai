"""Browser transport for public sample and authenticated household conversations."""

import asyncio
import hashlib
import json
import logging
import os
import re
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from dataclasses import dataclass
from functools import partial
from typing import Literal

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from pymongo.errors import PyMongoError
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from .atlas_memory import AtlasNoteRetriever
from .contacts import create_contacts_router
from .conversation import (
    MAX_AUDIO_BYTES,
    MAX_TEXT_LENGTH,
    AudioInput,
    ConversationError,
    ConversationService,
    TurnProvider,
    TurnResult,
)
from .embeddings import create_embedder
from .households import HouseholdStore, check_mutation, create_household_router
from .llm import create_companion_model
from .medications import create_medication_router
from .memory_retrieval import NoteRetriever
from .personal_memory import TurnMemory, memory_router
from .phone_audio import PhoneAudio, phone_audio_router
from .phone_config import PhoneConfig
from .phone_dispatch import create_phone_status_router, run_phone_dispatch
from .phone_settings import create_phone_settings_router
from .phone_voice import create_phone_voice_router
from .profile_voice import ProfileVoiceProvider, VoicePerson, VoiceProfile
from .providers import DemoProvider, ModalProvider, ModalSettings
from .reminder_audio import create_reminder_audio_router
from .settings import load_settings
from .speech import create_speech_service

NO_STORE = {"Cache-Control": "no-store"}
logger = logging.getLogger(__name__)
MAX_REQUEST_BYTES = MAX_AUDIO_BYTES + 16 * 1024
SESSION_ID = re.compile(r"[A-Za-z0-9_-]{43}")


class SessionResult(BaseModel):
    session_id: str
    mode: Literal["demo", "modal", "household"]
    audio_input: bool


class UploadTooLarge(MultiPartException):
    pass


class InMemoryTurnParser(MultiPartParser):
    # The complete request is bounded, so audio never rolls into a temporary file.
    spool_max_size = MAX_REQUEST_BYTES


async def bounded_request_stream(request: Request) -> AsyncIterator[bytes]:
    received = 0
    try:
        async for chunk in request.stream():
            received += len(chunk)
            if received > MAX_REQUEST_BYTES:
                raise UploadTooLarge("Recording is too large")
            yield chunk
    except ClientDisconnect:
        raise MultiPartException("Upload disconnected") from None


async def read_browser_turn(request: Request) -> tuple[str, str | AudioInput]:
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "multipart/form-data":
        raise ConversationError(415, "Send the audio or text in a multipart form.")

    too_large = "That recording is too large. Please try a shorter one."
    parser = InMemoryTurnParser(
        request.headers, bounded_request_stream(request), max_files=1, max_fields=2, max_part_size=8 * 1024
    )
    try:
        async with asyncio.timeout(30):
            form = await parser.parse()
    except UploadTooLarge:
        raise ConversationError(413, too_large) from None
    except (MultiPartException, MultipartParseError):
        raise ConversationError(422, "Send one message or one recording with the conversation ID.") from None
    except TimeoutError:
        raise ConversationError(408, "The upload took too long. Please try again.") from None

    try:
        if len(form) != len(form.multi_items()) or form.keys() - {"session_id", "text", "audio"}:
            raise ConversationError(422, "Send one message or one recording with the conversation ID.")
        session_id = form.get("session_id")
        if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
            raise ConversationError(422, "Start a conversation before sending a message.")

        text = form.get("text")
        audio = form.get("audio")
        if (text is None) == (audio is None):
            raise ConversationError(422, "Choose either a message or a recording.")
        if text is not None:
            if not isinstance(text, str) or not text.strip():
                raise ConversationError(422, "Type a message and try again.")
            normalized = text.strip()
            if len(normalized) > MAX_TEXT_LENGTH:
                raise ConversationError(422, "Please try a shorter message.")
            return session_id, normalized

        if not isinstance(audio, UploadFile):
            raise ConversationError(422, "Record a message and try again.")
        media_type = (audio.content_type or "application/octet-stream").partition(";")[0].strip().lower()
        if not re.fullmatch(r"audio/[a-z0-9.+-]+", media_type) and media_type not in {
            "video/webm", "video/mp4", "application/octet-stream"
        }:
            raise ConversationError(422, "That recording format is unsupported. Please try again or type your message.")
        data = await audio.read(MAX_AUDIO_BYTES + 1)
        if len(data) > MAX_AUDIO_BYTES:
            raise ConversationError(413, too_large)
        if not data:
            raise ConversationError(422, "The recording was empty. Please try again or type your message.")
        return session_id, AudioInput(data, media_type)
    finally:
        await form.close()


async def wait_for_disconnect(request: Request) -> None:
    while (await request.receive())["type"] != "http.disconnect":
        pass


async def expire_idle_sessions(conversations: ConversationService) -> None:
    while True:
        await asyncio.sleep(30)
        conversations.expire_sessions()


@dataclass(frozen=True)
class SharedProfile:
    owner: str
    version: str
    profile: VoiceProfile


def shared_profile(store: HouseholdStore, request: Request) -> SharedProfile:
    identity = store.resolve_request(request)
    if identity is None:
        raise ConversationError(401, "Sign in or pair this device to start a household conversation.")
    record = store.conversation_profile(identity)
    if record is None:
        raise ConversationError(403, "Profile sharing is unavailable. Check your household settings.")
    version = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    return SharedProfile(identity.token_hash, version, VoiceProfile(
        preferred_name=record["preferred_name"], form_of_address=record.get("form_of_address") or "",
        people=tuple(VoicePerson(person["name"], person["relationship"]) for person in record["family"]),
        contacts=tuple(VoicePerson(contact["name"], contact["relationship"]) for contact in record["contacts"]),
    ))


def create_app(provider: TurnProvider | None = None, household_store: HouseholdStore | None = None) -> FastAPI:
    store = household_store or HouseholdStore()
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        phone = PhoneConfig.from_environment()
        application.state.phone_config = phone
        settings = load_settings()
        application.state.settings = settings
        speech = create_speech_service(settings.speech)
        model = create_companion_model(settings.llm)
        embedder = create_embedder(settings.embeddings)
        retriever = NoteRetriever(embedder, settings.embeddings) if embedder else None
        if settings.embeddings.provider == "atlas":
            retriever = AtlasNoteRetriever(settings.embeddings)
        application.state.note_retriever = retriever
        application.state.speech = speech
        application.state.profile_voice = ProfileVoiceProvider(
            asr_path=os.getenv("DEMO_ASR_PATH", ""), voice_path=os.getenv("PIPER_VOICE_PATH", ""),
            speech=speech, model=model,
        )
        logger.info("Providers: %s", settings.describe())
        async with AsyncExitStack() as resources:
            phone_audio_client = await resources.enter_async_context(httpx.AsyncClient(trust_env=False))
            application.state.phone_audio = PhoneAudio.from_environment(phone_audio_client)
            resources.push_async_callback(speech.aclose)
            if model is not None:
                resources.push_async_callback(model.aclose)
            if embedder is not None:
                resources.callback(embedder.close)
            selected = provider
            if selected is None:
                settings = ModalSettings.from_environment()
                if settings is None:
                    selected = DemoProvider(os.getenv("DEMO_ASR_PATH", "").strip())
                else:
                    client = await resources.enter_async_context(httpx.AsyncClient(
                        timeout=httpx.Timeout(60.0, connect=10.0),
                        trust_env=False,
                    ))
                    selected = ModalProvider(settings, client)
            conversations = ConversationService(selected)
            application.state.conversations = conversations
            sweeper = asyncio.create_task(expire_idle_sessions(conversations))
            phone_worker = asyncio.create_task(run_phone_dispatch(store, phone)) if phone and phone.outbound_enabled else None
            application.state.phone_worker = phone_worker
            atlas_worker = asyncio.create_task(retriever.monitor_index(
                store, create=os.getenv("ATLAS_MEMORY_CREATE_INDEX") == "1",
            )) if isinstance(retriever, AtlasNoteRetriever) else None
            try:
                yield
            finally:
                if atlas_worker is not None:
                    atlas_worker.cancel()
                    with suppress(asyncio.CancelledError):
                        await atlas_worker
                if phone_worker is not None:
                    phone_worker.cancel()
                    with suppress(asyncio.CancelledError):
                        await phone_worker
                sweeper.cancel()
                with suppress(asyncio.CancelledError):
                    await sweeper
                await conversations.close()

    application = FastAPI(title="Companion Gateway", lifespan=lifespan)
    application.include_router(create_household_router(store))
    application.include_router(create_contacts_router(store))
    application.include_router(memory_router(store))
    application.include_router(create_medication_router(store))
    application.include_router(create_reminder_audio_router(store))
    application.include_router(create_phone_settings_router(store))
    application.include_router(create_phone_voice_router(store))
    application.include_router(phone_audio_router())
    application.include_router(create_phone_status_router(store))

    @application.exception_handler(ConversationError)
    async def handle_conversation_error(_request: Request, error: ConversationError) -> JSONResponse:
        return JSONResponse({"detail": error.detail}, status_code=error.status_code, headers=NO_STORE)

    @application.get("/api/health")
    @application.get("/health", include_in_schema=False)
    async def health(request: Request, response: Response) -> dict:
        response.headers.update(NO_STORE)
        settings = getattr(request.app.state, "settings", None)
        phone = getattr(request.app.state, "phone_config", None)
        providers = settings.describe() if settings else None
        retriever = getattr(request.app.state, "note_retriever", None)
        if providers and isinstance(retriever, AtlasNoteRetriever):
            providers["memory_recall"]["index_status"] = retriever.status
        return {
            "status": "ok",
            "providers": providers,
            "phone": {"inbound_configured": phone is not None, "outbound_enabled": bool(phone and phone.outbound_enabled),
                      "tts": "modal" if getattr(request.app.state, "phone_audio", None) else "twilio"},
        }

    @application.get("/api/ready", include_in_schema=False)
    async def ready(request: Request) -> JSONResponse:
        try:
            await run_in_threadpool(store.check_ready)
        except PyMongoError:
            return JSONResponse({"status": "unavailable", "database": "unavailable"}, status_code=503, headers=NO_STORE)
        worker = getattr(request.app.state, "phone_worker", None)
        if worker is not None and worker.done():
            return JSONResponse({"status": "unavailable", "phone_worker": "stopped"}, status_code=503, headers=NO_STORE)
        return JSONResponse({"status": "ready", "database": "mongodb"}, headers=NO_STORE)

    @application.post("/api/session")
    async def start_session(request: Request, response: Response) -> SessionResult:
        conversations: ConversationService = request.app.state.conversations
        response.headers.update(NO_STORE)
        return SessionResult(
            session_id=conversations.start_session(),
            mode=conversations.provider.mode,
            audio_input=conversations.provider.audio_input,
        )

    @application.post("/api/companion/session")
    async def start_private_session(request: Request, response: Response) -> SessionResult:
        check_mutation(request)
        context = await run_in_threadpool(shared_profile, store, request)
        conversations: ConversationService = request.app.state.conversations
        response.headers.update(NO_STORE)
        return SessionResult(
            session_id=conversations.start_session(owner=context.owner, profile_version=context.version),
            mode="household", audio_input=request.app.state.profile_voice.audio_input,
        )

    @application.post("/api/turn")
    async def turn(request: Request, response: Response) -> TurnResult:
        return await answer_turn(request, response)

    @application.post("/api/companion/turn")
    async def private_turn(request: Request, response: Response) -> TurnResult:
        check_mutation(request)
        context = await run_in_threadpool(shared_profile, store, request)
        return await answer_turn(request, response, context)

    async def answer_turn(request: Request, response: Response, context: SharedProfile | None = None) -> TurnResult:
        conversations: ConversationService = request.app.state.conversations
        memory = None
        if context:
            authorize = partial(store.authorize, request=request)
            retriever = getattr(request.app.state, "note_retriever", None)
            memory = await run_in_threadpool(TurnMemory.open, store, authorize, retriever)
        session_id, utterance = await read_browser_turn(request)
        voice = None
        if context:
            recall = partial(memory.reply, session_id=session_id) if memory else None
            notes = memory.model_notes if memory else None
            voice = request.app.state.profile_voice.for_profile(context.profile, recall, notes=notes)
        disconnect = asyncio.create_task(wait_for_disconnect(request))
        pending = asyncio.create_task(conversations.turn(
            session_id, utterance, owner=context.owner if context else None,
            profile_version=context.version if context else None,
            provider=voice,
        ))
        try:
            finished, _ = await asyncio.wait((disconnect, pending), return_when=asyncio.FIRST_COMPLETED)
            if disconnect in finished:
                raise ConversationError(499, "This request ended before the reply was ready.")
            result = await pending
            if context:
                # A busy speech engine may finish after a device or sharing grant was revoked.
                try:
                    latest = await run_in_threadpool(shared_profile, store, request)
                    if latest != context:
                        raise ConversationError(410, "Your shared profile changed. Start a new conversation.")
                    if memory:
                        await run_in_threadpool(memory.revalidate)
                except Exception:
                    conversations.end_session(session_id, owner=context.owner)
                    raise
            response.headers.update(NO_STORE)
            return result
        finally:
            disconnect.cancel()
            pending.cancel()
            await asyncio.gather(disconnect, pending, return_exceptions=True)

    @application.delete("/api/session/{session_id}", status_code=204)
    async def end_session(request: Request, session_id: str) -> Response:
        conversations: ConversationService = request.app.state.conversations
        conversations.end_session(session_id)
        return Response(status_code=204, headers=NO_STORE)

    @application.delete("/api/companion/session/{session_id}", status_code=204)
    async def end_private_session(request: Request, session_id: str) -> Response:
        check_mutation(request)
        identity = await run_in_threadpool(store.resolve_request, request)
        if identity:
            request.app.state.conversations.end_session(session_id, owner=identity.token_hash)
        return Response(status_code=204, headers=NO_STORE)

    return application


app = create_app()
