"""Signed Twilio voice menus and scoped, multi-turn phone conversation."""

import asyncio
import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass, field, replace
from functools import partial

from fastapi import APIRouter, HTTPException, Request, Response
from pymongo import ASCENDING
from starlette.concurrency import run_in_threadpool
from twilio.twiml.voice_response import Gather, VoiceResponse

from .conversation import MAX_TEXT_LENGTH, ConversationError
from .household_store import (
    DUMMY_PASSWORD_HASH,
    Document,
    HouseholdIdentity,
    HouseholdStore,
    IndexSpec,
    Transaction,
    now,
)
from .personal_memory import TurnMemory
from .phone_config import PhoneConfig, signed_phone_form, verify_phone_pin
from .phone_dispatch import (
    authorize_outgoing,
    deliver_phone_reminder,
    record_phone_outcome,
)
from .profile_voice import ProfileVoiceProvider, VoicePerson, VoiceProfile

PHONE_VOICE_INDEXES: list[IndexSpec] = [
    ("phone_voice_calls", [("call_sid", ASCENDING)], {"unique": True}),
    ("phone_voice_calls", [("nonce", ASCENDING)],
     {"unique": True, "partialFilterExpression": {"nonce": {"$type": "string"}}}),
    ("phone_voice_calls", [("expires_at", ASCENDING)], {}),
    ("phone_pin_failures", [("caller_key", ASCENDING), ("occurred_at", ASCENDING)], {}),
    ("phone_pin_failures", [("occurred_at", ASCENDING)], {}),
]

CALL_SECONDS = 12 * 60
PIN_WINDOW_SECONDS = 15 * 60
MAX_CALL_PIN_TRIES = 3
MAX_PHONE_PIN_FAILURES = 5
MAX_CALL_TURNS = 24
SPEECH_PAUSE_SECONDS = 3
CALL_SID = re.compile(r"CA[a-fA-F0-9]{32}")
NONCE = re.compile(r"[A-Za-z0-9_-]{32}")
SIX_DIGITS = re.compile(r"[0-9]{6}")
INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
OPT_OUT_WORDS = {"stop calling", "stop calling me", "stop phone calls", "no more calls", "opt out"}
END_WORDS = {"stop", "end", "end the call", "goodbye", "hang up"}
HELLO = "Hello. This is Daylily, an AI companion."
PIN_PROMPT = "Enter your six digit companion PIN on your keypad."
CALL_MENU = "If now is a good time, press one. Press two to decline. Press nine, or say stop calling, to stop scheduled calls."
CONSENT_MENU = (
    "This phone has been verified. To allow scheduled AI companion reminder calls to this number, press one. "
    "To continue without scheduled calls, press two."
)
ACK_MENU = "Press one if you heard the reminder. Press two to decline. Press nine, or say stop calling, to stop scheduled calls."
UNAVAILABLE = "I couldn’t continue this call. Goodbye."

# Twilio supplies transcripts and reads the reply. The same provider handles the text and personal memory rules.
PHONE_PROFILE_PROVIDER = ProfileVoiceProvider()


@dataclass(frozen=True)
class CallForm:
    sid: str
    direction: str
    origin: str = field(repr=False)
    destination: str = field(repr=False)
    digits: str = field(repr=False)
    speech: str = field(repr=False)
    answered_by: str

    @classmethod
    def from_form(cls, form: dict[str, str]) -> "CallForm":
        call = cls(
            form.get("CallSid", ""), form.get("Direction", ""), form.get("From", ""), form.get("To", ""),
            form.get("Digits", ""), form.get("SpeechResult", "").strip(), form.get("AnsweredBy", ""),
        )
        if not CALL_SID.fullmatch(call.sid) or call.direction not in {"inbound", "outbound-api"}:
            raise HTTPException(400, "Invalid call parameters.")
        return call

    def binding(self, config: PhoneConfig) -> str:
        scope = json.dumps([self.direction, self.origin, self.destination])
        return hmac.new(config.auth_token.encode(), scope.encode(), hashlib.sha256).hexdigest()

    def caller_key(self, config: PhoneConfig) -> str:
        number = self.origin if self.direction == "inbound" else self.destination
        return hmac.new(config.auth_token.encode(), f"phone-pin:{number}".encode(), hashlib.sha256).hexdigest()

    def opted_out(self) -> bool:
        return self.digits == "9" or spoken_command(self.speech) in OPT_OUT_WORDS


@dataclass(frozen=True)
class VoiceStep:
    response: VoiceResponse | None = None
    row: Document | None = None
    ended_session: str | None = None
    reminder: tuple[str, str, str] | None = None


def spoken_command(value: str) -> str:
    return " ".join(re.findall(r"[a-z]+", value.casefold()))


def twiml(response: VoiceResponse) -> Response:
    return Response(str(response), media_type="application/xml", headers={"Cache-Control": "no-store"})


def hangup(message: str | None = None) -> VoiceResponse:
    response = VoiceResponse()
    if message:
        response.say(message)
    response.hangup()
    return response


def menu(config: PhoneConfig, nonce: str, message: str, *, digits: int, speech: bool = False,
         before_menu: str | None = None, audio: str | None = None) -> VoiceResponse:
    response = VoiceResponse()
    if audio and before_menu is not None:
        response.play(config.url(audio))
    elif before_menu is not None:
        response.say(before_menu)
    gather = Gather(
        input="speech dtmf" if speech else "dtmf", action=config.url(f"/api/phone/step/{nonce}"),
        method="POST", num_digits=digits, timeout=8, action_on_empty_result=True, language="en-US" if speech else None,
        speech_timeout=SPEECH_PAUSE_SECONDS if speech else None,
    )
    if audio and before_menu is None:
        gather.play(config.url(audio))
    elif message:
        gather.say(message)
    response.append(gather)
    response.hangup()
    return response


def next_stage(db: Transaction, row: Document, stage: str) -> str:
    nonce = secrets.token_urlsafe(24)
    db.phone_voice_calls.update_one({"call_sid": row["call_sid"]}, {"$set": {"stage": stage, "nonce": nonce}})
    return nonce


def done(db: Transaction, row: Document, message: str | None = None) -> VoiceStep:
    db.phone_voice_calls.update_one(
        {"call_sid": row["call_sid"]}, {"$set": {"stage": "done", "nonce": None, "session_id": None}},
    )
    return VoiceStep(response=hangup(message), ended_session=row["session_id"])


def pin_limited(db: Transaction, caller_key: str, timestamp: int) -> bool:
    count = db.phone_pin_failures.count_documents(
        {"caller_key": caller_key, "occurred_at": {"$gt": timestamp - PIN_WINDOW_SECONDS}},
    )
    return count >= MAX_PHONE_PIN_FAILURES


def enrollment(db: Transaction, row: Document) -> Document | None:
    return db.phone_accounts.find_one({"household_id": row["household_id"], "revision": row["phone_revision"]})


def call_record(db: Transaction, sid: str) -> Document | None:
    return db.phone_voice_calls.find_one({"call_sid": sid})


def start_call(store: HouseholdStore, config: PhoneConfig, incoming: CallForm,
               attempt_id: str | None = None) -> VoiceResponse:
    is_outbound = attempt_id is not None
    if is_outbound:
        if incoming.direction != "outbound-api" or incoming.origin != config.number or not config.outbound_enabled:
            return hangup()
    elif incoming.direction != "inbound" or incoming.destination != config.number:
        return hangup()
    timestamp = now()
    binding = incoming.binding(config)
    with store.transaction(write=True) as db:
        db.phone_pin_failures.delete_many({"occurred_at": {"$lte": timestamp - PIN_WINDOW_SECONDS}})
        db.phone_voice_calls.delete_many({"expires_at": {"$lte": timestamp}})
        previous = call_record(db, incoming.sid)
        stage = "offer" if is_outbound else "inbound_pin"
        if previous is not None:
            if (previous["binding"] != binding or previous["attempt_id"] != attempt_id or previous["stage"] != stage
                    or previous["pin_tries"] or (is_outbound and incoming.answered_by != "human")):
                return hangup()
            nonce = previous["nonce"]
        else:
            if is_outbound:
                target = authorize_outgoing(db, store, attempt_id, incoming.sid, incoming.destination,
                                            incoming.origin, config=config)
                if target is None:
                    return hangup()
                if incoming.answered_by != "human":
                    record_phone_outcome(db, store, attempt_id, incoming.sid, "machine", config=config)
                    return hangup()
                household_id, revision = target["household_id"], target["account_revision"]
            else:
                target = db.phone_accounts.find_one({"number": incoming.origin}, ["household_id", "revision"])
                household_id, revision = (target["household_id"], target["revision"]) if target else (None, None)
            nonce = secrets.token_urlsafe(24)
            db.phone_voice_calls.insert_one({
                "call_sid": incoming.sid, "binding": binding, "caller_key": incoming.caller_key(config),
                "direction": incoming.direction, "household_id": household_id, "attempt_id": attempt_id,
                "phone_revision": revision, "sharing_revision": None, "stage": stage, "nonce": nonce,
                "pin_tries": 0, "silent_turns": 0, "turns": 0, "session_id": None,
                "expires_at": timestamp + CALL_SECONDS,
            })
    if is_outbound:
        return menu(config, nonce, f"{HELLO} {CALL_MENU}", digits=1, speech=True)
    return menu(config, nonce, f"{HELLO} {PIN_PROMPT}", digits=6)


def set_opt_out(db: Transaction, store: HouseholdStore, config: PhoneConfig, row: Document) -> VoiceStep:
    current = enrollment(db, row)
    if current is None or not current["verified"]:
        return done(db, row, UNAVAILABLE)
    if row["attempt_id"]:
        record_phone_outcome(db, store, row["attempt_id"], row["call_sid"], "opt_out", config=config)
    db.phone_accounts.update_one(
        {"household_id": row["household_id"], "revision": row["phone_revision"],
         "$or": [{"outbound": True}, {"requested_calls": True}]},
        {"$set": {"outbound": False, "requested_calls": False, "updated_at": now()}, "$inc": {"revision": 1}},
    )
    return done(db, row, "Scheduled calls are now off. Goodbye.")


def start_conversation(db: Transaction, store: HouseholdStore, config: PhoneConfig,
                       row: Document, *, prefix: str = "") -> VoiceStep:
    current = enrollment(db, row)
    consent = store.latest_consent(db, row["household_id"])
    if current is None or not current["verified"] or not consent or not consent["enabled"]:
        return done(db, row, f"{prefix} Shared conversation is unavailable. Goodbye.".strip())
    db.phone_voice_calls.update_one({"call_sid": row["call_sid"]}, {"$set": {"sharing_revision": consent["id"]}})
    nonce = next_stage(db, row, "conversation")
    message = f"{prefix} What would you like to talk about? You can say goodbye to end this call.".strip()
    return VoiceStep(response=menu(config, nonce, message, digits=1, speech=True))


def pin_step(db: Transaction, store: HouseholdStore, config: PhoneConfig,
             row: Document, incoming: CallForm) -> VoiceStep:
    outbound = row["stage"] == "outbound_pin"
    if not incoming.digits:
        if outbound:
            record_phone_outcome(db, store, row["attempt_id"], row["call_sid"], "no_input", config=config)
        return done(db, row)
    timestamp = now()
    if pin_limited(db, row["caller_key"], timestamp):
        if outbound:
            record_phone_outcome(db, store, row["attempt_id"], row["call_sid"], "failed", config=config)
        return done(db, row, UNAVAILABLE)

    current = enrollment(db, row)
    digest = current["pin_hash"] if current is not None else DUMMY_PASSWORD_HASH
    valid = SIX_DIGITS.fullmatch(incoming.digits) is not None and verify_phone_pin(incoming.digits, digest)
    if current is None or not valid:
        tries = row["pin_tries"] + 1
        db.phone_pin_failures.insert_one({"caller_key": row["caller_key"], "occurred_at": timestamp})
        db.phone_voice_calls.update_one({"call_sid": row["call_sid"]}, {"$set": {"pin_tries": tries}})
        if tries >= MAX_CALL_PIN_TRIES or pin_limited(db, row["caller_key"], timestamp):
            if outbound:
                record_phone_outcome(db, store, row["attempt_id"], row["call_sid"], "failed", config=config)
            return done(db, row, UNAVAILABLE)
        nonce = next_stage(db, row, row["stage"])
        return VoiceStep(response=menu(config, nonce, f"That didn’t work. {PIN_PROMPT}", digits=6))

    db.phone_pin_failures.delete_many({"caller_key": row["caller_key"]})
    if outbound:
        wording = deliver_phone_reminder(db, store, row["attempt_id"], row["call_sid"], config=config)
        if wording is None:
            return done(db, row, UNAVAILABLE)
        if INVALID_XML.search(wording):
            record_phone_outcome(db, store, row["attempt_id"], row["call_sid"], "failed", config=config)
            return done(db, row, UNAVAILABLE)
        nonce = next_stage(db, row, "reminder_ack")
        return VoiceStep(response=menu(config, nonce, ACK_MENU, digits=1, speech=True, before_menu=wording),
                         reminder=(row["attempt_id"], nonce, wording))

    if not current["verified"]:
        db.phone_accounts.update_one(
            {"household_id": row["household_id"], "revision": row["phone_revision"]},
            {"$set": {"verified": True, "updated_at": timestamp}, "$inc": {"revision": 1}},
        )
        db.phone_voice_calls.update_one({"call_sid": row["call_sid"]}, {"$inc": {"phone_revision": 1}})
        row = call_record(db, row["call_sid"])
    if current["requested_calls"] and not current["outbound"]:
        nonce = next_stage(db, row, "consent")
        return VoiceStep(response=menu(config, nonce, CONSENT_MENU, digits=1))
    return start_conversation(db, store, config, row, prefix="This phone has been verified.")


def consent_step(db: Transaction, store: HouseholdStore, config: PhoneConfig,
                 row: Document, incoming: CallForm) -> VoiceStep:
    current = enrollment(db, row)
    if current is None or not current["verified"] or not current["requested_calls"]:
        return done(db, row, UNAVAILABLE)
    if incoming.digits not in {"1", "2"}:
        return done(db, row, "Scheduled calls are still off. Goodbye.")
    allow = incoming.digits == "1"
    db.phone_accounts.update_one(
        {"household_id": row["household_id"], "revision": row["phone_revision"]},
        {"$set": {"outbound": allow, "requested_calls": False, "updated_at": now()}, "$inc": {"revision": 1}},
    )
    db.phone_voice_calls.update_one({"call_sid": row["call_sid"]}, {"$inc": {"phone_revision": 1}})
    row = call_record(db, row["call_sid"])
    prefix = "Scheduled calls are now allowed." if allow else "Scheduled calls are off."
    return start_conversation(db, store, config, row, prefix=prefix)


def outbound_step(db: Transaction, store: HouseholdStore, config: PhoneConfig,
                   row: Document, incoming: CallForm) -> VoiceStep:
    if incoming.opted_out():
        return set_opt_out(db, store, config, row)
    attempt = row["attempt_id"]
    if row["stage"] == "offer" and incoming.digits == "1":
        authorized = authorize_outgoing(db, store, attempt, incoming.sid, incoming.destination, incoming.origin, config=config)
        if authorized is None:
            return done(db, row, UNAVAILABLE)
        nonce = next_stage(db, row, "outbound_pin")
        return VoiceStep(response=menu(config, nonce, PIN_PROMPT, digits=6))
    outcome = {"1": "acknowledged", "2": "declined"}.get(incoming.digits, "no_input")
    succeeded = record_phone_outcome(db, store, attempt, incoming.sid, outcome, config=config)
    if row["stage"] == "reminder_ack" and outcome == "acknowledged" and succeeded:
        return done(db, row, "Thank you. I recorded that you heard the reminder. Goodbye.")
    return done(db, row, "Goodbye.")


def phone_participant(db: Transaction, store: HouseholdStore, call_sid: str, binding: str, *,
                      stage: str = "processing", nonce: str | None = None) -> HouseholdIdentity:
    row = call_record(db, call_sid)
    if (row is None or row["expires_at"] <= now() or row["binding"] != binding or row["stage"] != stage
            or (nonce is not None and row["nonce"] != nonce)
            or row["direction"] != "inbound"):
        raise HTTPException(403, "A verified call is required.")
    current = enrollment(db, row)
    consent = store.latest_consent(db, row["household_id"])
    if (current is None or not current["verified"] or not consent or not consent["enabled"]
            or consent["id"] != row["sharing_revision"]):
        raise HTTPException(403, "Shared conversation is unavailable.")
    return HouseholdIdentity(row["household_id"], "phone", f"phone:{call_sid}")


def process_step(store: HouseholdStore, config: PhoneConfig, incoming: CallForm, nonce: str) -> VoiceStep:
    binding = incoming.binding(config)
    with store.transaction(write=True) as db:
        row = db.phone_voice_calls.find_one({"nonce": nonce, "call_sid": incoming.sid})
        if row is None or row["binding"] != binding:
            # Consumed webhook retries must not repeat a private response or change state.
            return VoiceStep(response=hangup())
        if row["expires_at"] <= now():
            return done(db, row, UNAVAILABLE)
        stage = row["stage"]
        if stage in {"inbound_pin", "outbound_pin"}:
            return pin_step(db, store, config, row, incoming)
        if stage == "consent":
            return consent_step(db, store, config, row, incoming)
        if stage in {"offer", "reminder_ack"}:
            return outbound_step(db, store, config, row, incoming)
        if stage != "conversation":
            return done(db, row, UNAVAILABLE)

        db.phone_voice_calls.update_one({"call_sid": incoming.sid}, {"$set": {"stage": "processing", "nonce": None}})
        try:
            phone_participant(db, store, incoming.sid, binding)
        except HTTPException:
            return done(db, row, UNAVAILABLE)
        if incoming.opted_out():
            return set_opt_out(db, store, config, row)
        if spoken_command(incoming.speech) in END_WORDS or row["turns"] >= MAX_CALL_TURNS:
            return done(db, row, "Goodbye.")
        if not incoming.speech or len(incoming.speech) > MAX_TEXT_LENGTH:
            if row["silent_turns"] >= 2:
                return done(db, row, "We can talk another time. Goodbye.")
            db.phone_voice_calls.update_one({"call_sid": incoming.sid}, {"$inc": {"silent_turns": 1}})
            following = next_stage(db, row, "conversation")
            return VoiceStep(response=menu(config, following, "Take your time. I’m here when you’re ready.", digits=1, speech=True))
        return VoiceStep(row=call_record(db, incoming.sid))


def resolved_profile(db: Transaction, store: HouseholdStore, identity: HouseholdIdentity) -> tuple[str, VoiceProfile]:
    profile = store.shared_conversation_record(db, identity.household_id)
    if profile is None:
        raise HTTPException(403, "Shared conversation is unavailable.")
    version = hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
    return version, VoiceProfile(
        preferred_name=profile["preferred_name"], form_of_address=profile["form_of_address"],
        people=tuple(VoicePerson(person["name"], person["relationship"]) for person in profile["family"]),
        contacts=tuple(VoicePerson(contact["name"], contact["relationship"]) for contact in profile["contacts"]),
    )


def open_turn(store: HouseholdStore, authorize, retriever=None) -> tuple[HouseholdIdentity, str, VoiceProfile, TurnMemory | None]:
    with store.transaction() as db:
        identity = authorize(db)
        version, profile = resolved_profile(db, store, identity)
    return identity, version, profile, TurnMemory.open(store, authorize, retriever)


def finalize_turn(store: HouseholdStore, authorize, sid: str, session_id: str,
                  version: str, memory: TurnMemory | None) -> str:
    with store.transaction(write=True) as db:
        identity = authorize(db)
        current_version, _ = resolved_profile(db, store, identity)
        if version != current_version:
            raise HTTPException(403, "Shared conversation changed.")
        if memory:
            memory.check(db)
        row = call_record(db, sid)
        db.phone_voice_calls.update_one(
            {"call_sid": sid}, {"$set": {"session_id": session_id, "silent_turns": 0}, "$inc": {"turns": 1}},
        )
        return next_stage(db, row, "conversation")


def allow_reply_audio(store, authorize, nonce, version, memory):
    with store.transaction() as db:
        try:
            identity = authorize(db, stage="conversation", nonce=nonce)
            current_version, _ = resolved_profile(db, store, identity)
            if memory:
                replace(memory, authorize=partial(authorize, stage="conversation", nonce=nonce)).check(db)
        except (ConversationError, HTTPException):
            return False
        return version == current_version


def allow_reminder_audio(store, config, sid, attempt, nonce):
    with store.transaction() as db:
        row = call_record(db, sid)
        return bool(row and row["stage"] == "reminder_ack" and row["nonce"] == nonce and row["expires_at"] > now()
                    and record_phone_outcome(db, store, attempt, sid, "accepted", config=config))


def close_turn(store: HouseholdStore, sid: str) -> None:
    with store.transaction(write=True) as db:
        row = call_record(db, sid)
        if row is not None and row["stage"] == "processing":
            done(db, row)


async def talk(request: Request, store: HouseholdStore, config: PhoneConfig,
               incoming: CallForm, row: Document) -> VoiceResponse:
    conversations = request.app.state.conversations
    authorize = partial(phone_participant, store=store, call_sid=incoming.sid, binding=row["binding"])
    session_id = row["session_id"]
    owner = f"phone:{incoming.sid}"
    try:
        async with asyncio.timeout(13):
            identity, version, profile, memory = await run_in_threadpool(
                open_turn, store, authorize, getattr(request.app.state, "note_retriever", None))
            if session_id is None:
                session_id = conversations.start_session(owner=identity.token_hash, profile_version=version)
            recall = partial(memory.reply, session_id=session_id) if memory else None
            notes = memory.model_notes if memory else None
            configured = getattr(request.app.state, "profile_voice", None) or PHONE_PROFILE_PROVIDER
            voice = configured.for_profile(profile, recall, channel="phone", notes=notes, speak=False)
            result = await conversations.turn(session_id, incoming.speech, owner=owner, profile_version=version, provider=voice)
            reply = INVALID_XML.sub("", result.reply)
            nonce = await run_in_threadpool(finalize_turn, store, authorize, incoming.sid, session_id, version, memory)
            speech = getattr(request.app.state, "phone_audio", None)
            path = None
            if speech:
                allowed = partial(allow_reply_audio, store, authorize, nonce, version, memory)
                audio = await speech.synthesize(reply)
                if not await run_in_threadpool(allowed):
                    return hangup(UNAVAILABLE)
                if audio:
                    path = speech.issue(audio, allowed)
            return menu(config, nonce, "" if path else reply, digits=1, speech=True, audio=path)
    except (ConversationError, HTTPException, TimeoutError):
        if session_id:
            conversations.end_session(session_id, owner=owner)
        await run_in_threadpool(close_turn, store, incoming.sid)
        return hangup(UNAVAILABLE)
    except asyncio.CancelledError:
        if session_id:
            conversations.end_session(session_id, owner=owner)
        await run_in_threadpool(close_turn, store, incoming.sid)
        raise


async def authenticated_call(request: Request) -> tuple[PhoneConfig, CallForm]:
    config = getattr(request.app.state, "phone_config", None)
    if config is None:
        raise HTTPException(503, "Telephone service is unavailable.")
    return config, CallForm.from_form(await signed_phone_form(request, config))


def create_phone_voice_router(store: HouseholdStore) -> APIRouter:
    router = APIRouter(prefix="/api/phone", tags=["Phone webhooks"])

    @router.post("/incoming", include_in_schema=False)
    async def inbound(request: Request) -> Response:
        config, incoming = await authenticated_call(request)
        return twiml(await run_in_threadpool(start_call, store, config, incoming))

    @router.post("/outgoing/{attempt_id}", include_in_schema=False)
    async def outbound(request: Request, attempt_id: str) -> Response:
        config, incoming = await authenticated_call(request)
        return twiml(await run_in_threadpool(start_call, store, config, incoming, attempt_id))

    @router.post("/step/{nonce}", include_in_schema=False)
    async def advance(request: Request, nonce: str) -> Response:
        config, incoming = await authenticated_call(request)
        if not NONCE.fullmatch(nonce):
            return twiml(hangup())
        step = await run_in_threadpool(process_step, store, config, incoming, nonce)
        if step.ended_session:
            request.app.state.conversations.end_session(step.ended_session, owner=f"phone:{incoming.sid}")
        if step.row is not None:
            return twiml(await talk(request, store, config, incoming, step.row))
        speech = getattr(request.app.state, "phone_audio", None)
        if speech and step.reminder:
            attempt, next_nonce, wording = step.reminder
            allowed = partial(allow_reminder_audio, store, config, incoming.sid, attempt, next_nonce)
            if not await run_in_threadpool(allowed):
                return twiml(hangup(UNAVAILABLE))
            audio = await speech.synthesize(wording)
            if not await run_in_threadpool(allowed):
                return twiml(hangup(UNAVAILABLE))
            path = speech.issue(audio, allowed) if audio else None
            if path:
                return twiml(menu(config, next_nonce, ACK_MENU, digits=1, speech=True, before_menu=wording, audio=path))
        return twiml(step.response or hangup(UNAVAILABLE))

    return router
