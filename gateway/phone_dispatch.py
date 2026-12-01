"""Durable claims and signed callback reconciliation for scheduled calls."""

import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from .household_store import Document, HouseholdStore, IndexSpec, Transaction, now
from .medications import (
    Occurrence,
    actionable,
    current_schedules,
    currently_visible,
    delivery_actor,
    in_quiet_hours,
    logical_slot,
    record_occurrence,
    save_event,
    select_schedule,
)
from .phone_config import E164, PhoneConfig, signed_phone_form

PHONE_DISPATCH_INDEXES: list[IndexSpec] = [
    ("phone_dispatch_attempts", [("id", ASCENDING)], {"unique": True}),
    ("phone_dispatch_attempts", [("occurrence_id", ASCENDING)], {"unique": True}),
    ("phone_dispatch_attempts", [("call_sid", ASCENDING)],
     {"unique": True, "partialFilterExpression": {"call_sid": {"$type": "string"}}}),
    ("phone_dispatch_attempts", [("schedule_id", ASCENDING), ("local_date", ASCENDING), ("local_time", ASCENDING)],
     {"unique": True}),
    ("phone_dispatch_attempts", [("household_id", ASCENDING), ("created_at", ASCENDING)], {}),
    ("phone_dispatch_attempts", [("created_at", ASCENDING), ("status", ASCENDING)], {}),
]

CALL_SID = re.compile(r"CA[0-9a-fA-F]{32}")
SEQUENCE = re.compile(r"[0-9]{1,9}")
PROGRESS = {"queued": 0, "initiated": 1, "ringing": 2, "in-progress": 3}
TERMINAL = {"busy", "canceled", "completed", "failed", "no-answer"}
ACTIVE_STATES = ["dispatching", "submitted", "uncertain", "queued", "initiated", "ringing", "in-progress"]
VOICE_OUTCOMES = {"acknowledged", "declined", "opt_out", "unanswered", "no_input", "failed", "machine"}
POLL_SECONDS = 10
DAILY_SECONDS = 24 * 60 * 60

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DispatchClaim:
    id: str
    destination: str = field(repr=False)


def recent_phone_calls(db: Transaction, household_id: str) -> list[dict]:
    rows = db.phone_dispatch_attempts.find(
        {"household_id": household_id}, ["status", "voice_outcome", "created_at"],
        sort=[("created_at", DESCENDING), ("_id", DESCENDING)], limit=10,
    )
    return [{"status": row["voice_outcome"] if row["voice_outcome"] is not None else row["status"],
             "created_at": row["created_at"]} for row in rows]


ELIGIBLE_ACCOUNT = {"verified": True, "outbound": True, "pin_hash": {"$nin": [None, ""]}}


def _with_timezone(db: Transaction, accounts: list[Document]) -> list[Document]:
    """Stand-in for ``phone_accounts JOIN households``: each account gains its household's timezone."""
    if not accounts:
        return []
    zones = {row["id"]: row["timezone"] for row in db.households.find(
        {"id": {"$in": [account["household_id"] for account in accounts]}}, ["id", "timezone"],
    )}
    return [{**account, "timezone": zones[account["household_id"]]}
            for account in accounts if account["household_id"] in zones]


def _account(db: Transaction, household: str) -> Document | None:
    account = db.phone_accounts.find_one({"household_id": household, **ELIGIBLE_ACCOUNT})
    joined = _with_timezone(db, [account] if account else [])
    return joined[0] if joined else None


def _phone_quiet(account: Document, timestamp: int) -> bool:
    wall_time = datetime.fromtimestamp(timestamp, ZoneInfo(account["timezone"])).strftime("%H:%M")
    return in_quiet_hours(wall_time, account)


def _attempt(db: Transaction, attempt_id: str) -> Document | None:
    return db.phone_dispatch_attempts.find_one({"id": attempt_id})


def _slot_filter(item: Occurrence) -> Document:
    schedule_id, local_date, local_time = logical_slot(item)
    return {"schedule_id": schedule_id, "local_date": local_date, "local_time": local_time}


def _slot_record(db: Transaction, item: Occurrence) -> Document | None:
    return db.medication_occurrences.find_one(_slot_filter(item), ["id", "status"])


def _owns_delivery(db: Transaction, attempt: Document, record: Document) -> bool:
    if record["id"] != attempt["occurrence_id"] or record["status"] != "delivered":
        return False
    actor = delivery_actor(db, record["id"])
    return actor is not None and (actor["actor_role"], actor["actor_id"]) == ("phone", attempt["id"])


def _current_slot(db, store, attempt, config, timestamp) -> Occurrence | None:
    if (
        not config.outbound_enabled
        or attempt["from_number"] != config.number
        or attempt["to_number"] not in config.allowed_numbers
    ):
        return None
    household = attempt["household_id"]
    account = _account(db, household)
    grant = store.latest_consent(db, household)
    if (
        account is None or account["revision"] != attempt["account_revision"]
        or account["number"] != attempt["to_number"] or _phone_quiet(account, timestamp)
        or not grant or not grant["enabled"] or grant["id"] != attempt["sharing_revision"]
    ):
        return None
    schedule = select_schedule(db, household, attempt["schedule_id"])
    if schedule is None or schedule["version"] != attempt["schedule_version"]:
        return None
    return next((
        item for item in currently_visible(schedule, timestamp)
        if item.id == attempt["occurrence_id"] and actionable(item, schedule, timestamp)
    ), None)


def _claim(store: HouseholdStore, config: PhoneConfig) -> DispatchClaim | None:
    timestamp = now()
    with store.transaction(write=True) as db:
        daily = db.phone_dispatch_attempts.count_documents({"created_at": {"$gt": timestamp - DAILY_SECONDS}})
        # A provider may queue an accepted call beyond the reminder window. An
        # ambiguous or accepted attempt occupies its permit until a terminal event.
        active = list(db.phone_dispatch_attempts.find({"status": {"$in": ACTIVE_STATES}}, ["household_id"]))
        if daily >= config.max_calls_per_day or len(active) >= config.max_active_calls:
            return None
        busy = {row["household_id"] for row in active}
        eligible = []
        for account in _with_timezone(db, list(db.phone_accounts.find(ELIGIBLE_ACCOUNT))):
            household, number = account["household_id"], account["number"]
            if household in busy or number not in config.allowed_numbers or not E164.fullmatch(number):
                continue
            grant = store.latest_consent(db, household)
            if not grant or not grant["enabled"] or _phone_quiet(account, timestamp):
                continue
            for schedule in current_schedules(db, household):
                for item in currently_visible(schedule, timestamp):
                    if not actionable(item, schedule, timestamp) or _slot_record(db, item) is not None:
                        continue
                    attempted = db.phone_dispatch_attempts.find_one(_slot_filter(item), ["id"])
                    if attempted is None:
                        eligible.append((item, account, grant["id"]))
        if not eligible:
            return None
        item, account, sharing_revision = min(eligible, key=lambda entry: (entry[0].due_at, entry[0].id))
        attempt_id = uuid4().hex
        db.phone_dispatch_attempts.insert_one({
            "id": attempt_id, "household_id": account["household_id"], "schedule_id": item.schedule_id,
            "schedule_version": item.schedule_version, "occurrence_id": item.id, "local_date": item.local_date,
            "local_time": item.local_time, "due_at": item.due_at, "account_revision": account["revision"],
            "sharing_revision": sharing_revision, "to_number": account["number"], "from_number": config.number,
            "call_sid": None, "status": "dispatching", "voice_outcome": None, "sequence_number": -1,
            "created_at": timestamp, "updated_at": timestamp,
        })
        return DispatchClaim(attempt_id, account["number"])


def _validate_dispatch(store: HouseholdStore, config: PhoneConfig, claim: DispatchClaim) -> bool:
    timestamp = now()
    with store.transaction(write=True) as db:
        attempt = _attempt(db, claim.id)
        if attempt is None or attempt["status"] != "dispatching" or attempt["call_sid"] is not None:
            return False
        item = _current_slot(db, store, attempt, config, timestamp)
        if item is not None and _slot_record(db, item) is None:
            return True
        db.phone_dispatch_attempts.update_one(
            {"id": claim.id}, {"$set": {"status": "suppressed", "updated_at": timestamp}},
        )
        return False


def _bind_sid(db, attempt, call_sid: str, timestamp: int) -> bool:
    if not CALL_SID.fullmatch(call_sid):
        return False
    if attempt["call_sid"] is not None:
        return attempt["call_sid"] == call_sid
    owner = db.phone_dispatch_attempts.find_one({"call_sid": call_sid}, ["id"])
    if owner is not None:
        return False
    db.phone_dispatch_attempts.update_one(
        {"id": attempt["id"]}, {"$set": {"call_sid": call_sid, "updated_at": timestamp}},
    )
    return True


def _finish_submission(store, config, claim, status: str, call_sid: str | None) -> None:
    timestamp = now()
    with store.transaction(write=True) as db:
        attempt = _attempt(db, claim.id)
        if attempt is None or attempt["status"] != "dispatching":
            return  # A signed webhook may have arrived before the HTTP result.
        if call_sid is not None and not _bind_sid(db, attempt, call_sid, timestamp):
            status = "uncertain"
        if attempt["call_sid"] is not None:
            status = "submitted"
        db.phone_dispatch_attempts.update_one({"id": claim.id}, {"$set": {"status": status, "updated_at": timestamp}})
        if status == "rejected":
            item = _current_slot(db, store, attempt, config, timestamp)
            if item is not None:
                _settle_slot(db, attempt, item, "failed", timestamp)


async def _submit(store, config, client: httpx.AsyncClient, claim: DispatchClaim) -> None:
    if not await run_in_threadpool(_validate_dispatch, store, config, claim):
        return
    status, call_sid = "uncertain", None
    try:
        response = await client.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{config.account_sid}/Calls.json",
            auth=(config.account_sid, config.auth_token),
            data={
                "From": config.number, "To": claim.destination,
                "Url": config.url(f"/api/phone/outgoing/{claim.id}"), "Method": "POST",
                "StatusCallback": config.url(f"/api/phone/status/{claim.id}"),
                "StatusCallbackMethod": "POST",
                "StatusCallbackEvent": ["initiated", "ringing", "answered", "completed"],
                "MachineDetection": "Enable", "Record": "false", "Timeout": "20", "TimeLimit": "120",
            },
        )
        if response.status_code == 201:
            result = response.json()
            if isinstance(result, dict) and isinstance(result.get("sid"), str) and CALL_SID.fullmatch(result["sid"]):
                call_sid, status = result["sid"], "submitted"
        elif 400 <= response.status_code < 500 and response.status_code != 408:
            status = "rejected"
    except (httpx.RequestError, ValueError):
        # The provider may already have the call. Only a signed callback can
        # reconcile an uncertain submission, and the occurrence remains claimed.
        pass
    await run_in_threadpool(_finish_submission, store, config, claim, status, call_sid)


async def dispatch_phone_once(store: HouseholdStore, config: PhoneConfig, client: httpx.AsyncClient) -> int:
    if not config.outbound_enabled:
        return 0
    processed = 0
    for _ in range(config.max_active_calls):
        claim = await run_in_threadpool(_claim, store, config)
        if claim is None:
            break
        await _submit(store, config, client, claim)
        processed += 1
    return processed


async def run_phone_dispatch(store: HouseholdStore, config: PhoneConfig) -> None:
    if not config.outbound_enabled:
        return
    async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=3), trust_env=False) as client:
        while True:
            try:
                await dispatch_phone_once(store, config, client)
            except PyMongoError as error:
                logger.warning("Telephone dispatch paused for a database error (%s)", type(error).__name__)
            await asyncio.sleep(POLL_SECONDS)


def _voice_attempt(db, attempt_id: str, call_sid: str) -> Document | None:
    if not CALL_SID.fullmatch(call_sid):
        return None
    attempt = _attempt(db, attempt_id)
    if (
        attempt is None or attempt["voice_outcome"] is not None
        or attempt["status"] in TERMINAL | {"rejected", "suppressed"}
        or (attempt["call_sid"] is not None and attempt["call_sid"] != call_sid)
    ):
        return None
    return attempt


def authorize_outgoing(
    db: Transaction, store: HouseholdStore, attempt_id: str, call_sid: str,
    to_number: str, from_number: str, *, config: PhoneConfig,
) -> Document | None:
    """Bind the signed outgoing callback and check live grants before any prompt."""
    timestamp = now()
    attempt = _voice_attempt(db, attempt_id, call_sid)
    if attempt is None or to_number != attempt["to_number"] or from_number != attempt["from_number"]:
        return None
    item = _current_slot(db, store, attempt, config, timestamp)
    if item is None:
        return None
    existing = _slot_record(db, item)
    if existing is not None and not _owns_delivery(db, attempt, existing):
        return None
    if not _bind_sid(db, attempt, call_sid, timestamp):
        return None
    return _attempt(db, attempt_id)


def deliver_phone_reminder(
    db: Transaction, store: HouseholdStore, attempt_id: str, call_sid: str, *, config: PhoneConfig,
) -> str | None:
    """Claim the shared medication record after the voice flow verifies the PIN."""
    timestamp = now()
    attempt = _voice_attempt(db, attempt_id, call_sid)
    if attempt is None or attempt["call_sid"] != call_sid:
        return None
    item = _current_slot(db, store, attempt, config, timestamp)
    if item is None or _slot_record(db, item) is not None:
        return None
    record_occurrence(db, item, "delivered", timestamp, ("phone", attempt_id))
    return item.wording


def _settle_slot(db, attempt, item, status, timestamp):
    recorded = _slot_record(db, item)
    actor = ("phone", attempt["id"])
    if recorded is None:
        record_occurrence(db, item, status, timestamp, actor)
    elif _owns_delivery(db, attempt, recorded):
        save_event(db, item.id, status, timestamp, actor)


def record_phone_outcome(
    db: Transaction, store: HouseholdStore, attempt_id: str, call_sid: str, outcome: str,
    *, config: PhoneConfig,
) -> bool:
    """Store voice outcomes without attributing an unverified answer to the participant."""
    timestamp = now()
    attempt = _voice_attempt(db, attempt_id, call_sid)
    if attempt is None or attempt["call_sid"] != call_sid:
        return False
    item = _current_slot(db, store, attempt, config, timestamp)
    if item is None:
        return False
    recorded = _slot_record(db, item)
    delivered = recorded is not None and _owns_delivery(db, attempt, recorded)
    if outcome == "accepted":
        return delivered
    if outcome == "opted_out":
        outcome = "opt_out"
    if outcome not in VOICE_OUTCOMES or (outcome == "acknowledged" and not delivered):
        return False
    if outcome in {"acknowledged", "declined"} and delivered:
        _settle_slot(db, attempt, item, outcome, timestamp)
    elif outcome in {"machine", "no_input", "unanswered", "failed", "opt_out"}:
        _settle_slot(db, attempt, item, "failed" if outcome == "failed" else "unanswered", timestamp)
    db.phone_dispatch_attempts.update_one(
        {"id": attempt_id}, {"$set": {"voice_outcome": outcome, "updated_at": timestamp}},
    )
    return True


def _apply_callback(store: HouseholdStore, config: PhoneConfig, attempt_id: str, form: dict[str, str]) -> None:
    sequence = form.get("SequenceNumber", "")
    status, call_sid = form.get("CallStatus", ""), form.get("CallSid", "")
    if not SEQUENCE.fullmatch(sequence) or (status not in PROGRESS and status not in TERMINAL):
        return
    timestamp = now()
    with store.transaction(write=True) as db:
        attempt = _attempt(db, attempt_id)
        if (
            attempt is None or attempt["status"] in TERMINAL | {"suppressed", "rejected"}
            or int(sequence) <= attempt["sequence_number"]
            or attempt["from_number"] != config.number or attempt["to_number"] not in config.allowed_numbers
            or form.get("From") != attempt["from_number"] or form.get("To") != attempt["to_number"]
            or (status in PROGRESS and PROGRESS[status] < PROGRESS.get(attempt["status"], -1))
            or not _bind_sid(db, attempt, call_sid, timestamp)
        ):
            return
        db.phone_dispatch_attempts.update_one(
            {"id": attempt_id},
            {"$set": {"status": status, "sequence_number": int(sequence), "updated_at": timestamp}},
        )
        if status in TERMINAL:
            item = _current_slot(db, store, attempt, config, timestamp)
            if item is not None:
                _settle_slot(db, attempt, item, "failed" if status in {"failed", "canceled"} else "unanswered", timestamp)


def create_phone_status_router(store: HouseholdStore) -> APIRouter:
    router = APIRouter(prefix="/api/phone/status", tags=["Telephone"])

    @router.post("/{attempt_id}", status_code=204)
    async def status(attempt_id: str, request: Request) -> Response:
        config = getattr(request.app.state, "phone_config", None)
        form = await signed_phone_form(request, config)
        await run_in_threadpool(_apply_callback, store, config, attempt_id, form)
        return Response(status_code=204, headers={"Cache-Control": "no-store"})

    return router
