"""Durable claims and signed callback reconciliation for scheduled calls."""

import asyncio
import logging
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Request, Response
from starlette.concurrency import run_in_threadpool

from .household_store import HouseholdStore, now
from .medications import (
    CURRENT_SCHEDULES,
    Occurrence,
    actionable,
    currently_visible,
    delivery_actor,
    in_quiet_hours,
    logical_slot,
    record_occurrence,
    save_event,
    select_schedule,
)
from .phone_config import E164, PhoneConfig, signed_phone_form

PHONE_DISPATCH_SCHEMA = """
CREATE TABLE IF NOT EXISTS phone_dispatch_attempts (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id),
    schedule_id TEXT NOT NULL,
    schedule_version INTEGER NOT NULL,
    occurrence_id TEXT NOT NULL UNIQUE,
    local_date TEXT NOT NULL,
    local_time TEXT NOT NULL,
    due_at INTEGER NOT NULL,
    account_revision INTEGER NOT NULL,
    sharing_revision INTEGER NOT NULL,
    to_number TEXT NOT NULL,
    from_number TEXT NOT NULL,
    call_sid TEXT UNIQUE,
    status TEXT NOT NULL,
    voice_outcome TEXT,
    sequence_number INTEGER NOT NULL DEFAULT -1,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    UNIQUE (schedule_id, local_date, local_time),
    FOREIGN KEY (schedule_id, schedule_version) REFERENCES medication_schedule_versions(schedule_id, version)
);
CREATE INDEX IF NOT EXISTS phone_attempts_recent ON phone_dispatch_attempts(household_id, created_at);
CREATE INDEX IF NOT EXISTS phone_attempts_capacity ON phone_dispatch_attempts(created_at, status);
"""

CALL_SID = re.compile(r"CA[0-9a-fA-F]{32}")
SEQUENCE = re.compile(r"[0-9]{1,9}")
PROGRESS = {"queued": 0, "initiated": 1, "ringing": 2, "in-progress": 3}
TERMINAL = {"busy", "canceled", "completed", "failed", "no-answer"}
ACTIVE_STATES = "'dispatching','submitted','uncertain','queued','initiated','ringing','in-progress'"
VOICE_OUTCOMES = {"acknowledged", "declined", "opt_out", "unanswered", "no_input", "failed", "machine"}
POLL_SECONDS = 10
DAILY_SECONDS = 24 * 60 * 60

logger = logging.getLogger(__name__)


def migrate_phone_medication_actor(db: sqlite3.Connection) -> None:
    """Extend the actor constraint inside the household schema transaction."""
    definition = db.execute(
        "SELECT sql FROM sqlite_schema WHERE type='table' AND name='medication_occurrence_events'"
    ).fetchone()[0]
    if "'phone'" in definition:
        return
    db.execute("ALTER TABLE medication_occurrence_events RENAME TO medication_occurrence_events_previous")
    db.execute("""
        CREATE TABLE medication_occurrence_events (
            id INTEGER PRIMARY KEY,
            occurrence_id TEXT NOT NULL REFERENCES medication_occurrences(id),
            status TEXT NOT NULL,
            recorded_at INTEGER NOT NULL,
            actor_role TEXT NOT NULL CHECK (actor_role IN ('owner', 'device', 'phone', 'system')),
            actor_id TEXT
        )
    """)
    db.execute("""
        INSERT INTO medication_occurrence_events (id, occurrence_id, status, recorded_at, actor_role, actor_id)
        SELECT id, occurrence_id, status, recorded_at, actor_role, actor_id
        FROM medication_occurrence_events_previous
    """)
    db.execute("DROP TABLE medication_occurrence_events_previous")
    db.execute("CREATE INDEX medication_occurrence_events_order ON medication_occurrence_events(occurrence_id, id)")


@dataclass(frozen=True)
class DispatchClaim:
    id: str
    destination: str = field(repr=False)


def recent_phone_calls(db: sqlite3.Connection, household_id: str) -> list[dict]:
    rows = db.execute(
        """SELECT coalesce(voice_outcome, status) AS status, created_at FROM phone_dispatch_attempts
           WHERE household_id=? ORDER BY created_at DESC, rowid DESC LIMIT 10""",
        (household_id,),
    )
    return [dict(row) for row in rows]


def _account(db: sqlite3.Connection, household: str) -> sqlite3.Row | None:
    return db.execute(
        """SELECT p.*, h.timezone FROM phone_accounts p JOIN households h ON h.id=p.household_id
           WHERE p.household_id=? AND p.verified=1 AND p.outbound=1 AND length(p.pin_hash)>0""",
        (household,),
    ).fetchone()


def _phone_quiet(account: sqlite3.Row, timestamp: int) -> bool:
    wall_time = datetime.fromtimestamp(timestamp, ZoneInfo(account["timezone"])).strftime("%H:%M")
    return in_quiet_hours(wall_time, account)


def _attempt(db: sqlite3.Connection, attempt_id: str) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM phone_dispatch_attempts WHERE id=?", (attempt_id,)).fetchone()


def _slot_record(db: sqlite3.Connection, item: Occurrence) -> sqlite3.Row | None:
    return db.execute(
        "SELECT id,status FROM medication_occurrences WHERE schedule_id=? AND local_date=? AND local_time=?",
        logical_slot(item),
    ).fetchone()


def _owns_delivery(db: sqlite3.Connection, attempt: sqlite3.Row, record: sqlite3.Row) -> bool:
    if record["id"] != attempt["occurrence_id"] or record["status"] != "delivered":
        return False
    actor = delivery_actor(db, record["id"])
    return actor is not None and tuple(actor) == ("phone", attempt["id"])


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
        daily = db.execute(
            "SELECT count(*) FROM phone_dispatch_attempts WHERE created_at>?", (timestamp - DAILY_SECONDS,),
        ).fetchone()[0]
        # A provider may queue an accepted call beyond the reminder window. An
        # ambiguous or accepted attempt occupies its permit until a terminal event.
        active = db.execute(
            f"SELECT household_id FROM phone_dispatch_attempts WHERE status IN ({ACTIVE_STATES})"
        ).fetchall()
        if daily >= config.max_calls_per_day or len(active) >= config.max_active_calls:
            return None
        busy = {row[0] for row in active}
        eligible = []
        for account in db.execute(
            """SELECT p.*, h.timezone FROM phone_accounts p JOIN households h ON h.id=p.household_id
               WHERE p.verified=1 AND p.outbound=1 AND length(p.pin_hash)>0"""
        ):
            household, number = account["household_id"], account["number"]
            if household in busy or number not in config.allowed_numbers or not E164.fullmatch(number):
                continue
            grant = store.latest_consent(db, household)
            if not grant or not grant["enabled"] or _phone_quiet(account, timestamp):
                continue
            for schedule in db.execute(CURRENT_SCHEDULES, (household,)):
                for item in currently_visible(schedule, timestamp):
                    if not actionable(item, schedule, timestamp) or _slot_record(db, item) is not None:
                        continue
                    attempted = db.execute(
                        "SELECT 1 FROM phone_dispatch_attempts WHERE schedule_id=? AND local_date=? AND local_time=?",
                        logical_slot(item),
                    ).fetchone()
                    if attempted is None:
                        eligible.append((item, account, grant["id"]))
        if not eligible:
            return None
        item, account, sharing_revision = min(eligible, key=lambda entry: (entry[0].due_at, entry[0].id))
        attempt_id = uuid4().hex
        db.execute(
            """INSERT INTO phone_dispatch_attempts (
                   id, household_id, schedule_id, schedule_version, occurrence_id, local_date, local_time,
                   due_at, account_revision, sharing_revision, to_number, from_number, status, created_at, updated_at
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'dispatching',?,?)""",
            (attempt_id, account["household_id"], item.schedule_id, item.schedule_version, item.id,
             item.local_date, item.local_time, item.due_at, account["revision"], sharing_revision,
             account["number"], config.number, timestamp, timestamp),
        )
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
        db.execute("UPDATE phone_dispatch_attempts SET status='suppressed', updated_at=? WHERE id=?", (timestamp, claim.id))
        return False


def _bind_sid(db, attempt, call_sid: str, timestamp: int) -> bool:
    if not CALL_SID.fullmatch(call_sid):
        return False
    if attempt["call_sid"] is not None:
        return attempt["call_sid"] == call_sid
    owner = db.execute("SELECT id FROM phone_dispatch_attempts WHERE call_sid=?", (call_sid,)).fetchone()
    if owner is not None:
        return False
    db.execute("UPDATE phone_dispatch_attempts SET call_sid=?, updated_at=? WHERE id=?", (call_sid, timestamp, attempt["id"]))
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
        db.execute("UPDATE phone_dispatch_attempts SET status=?, updated_at=? WHERE id=?", (status, timestamp, claim.id))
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
            except sqlite3.Error as error:
                logger.warning("Telephone dispatch paused for a database error (%s)", type(error).__name__)
            await asyncio.sleep(POLL_SECONDS)


def _voice_attempt(db, attempt_id: str, call_sid: str) -> sqlite3.Row | None:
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
    db: sqlite3.Connection, store: HouseholdStore, attempt_id: str, call_sid: str,
    to_number: str, from_number: str, *, config: PhoneConfig,
) -> sqlite3.Row | None:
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
    db: sqlite3.Connection, store: HouseholdStore, attempt_id: str, call_sid: str, *, config: PhoneConfig,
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
    db: sqlite3.Connection, store: HouseholdStore, attempt_id: str, call_sid: str, outcome: str,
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
    db.execute(
        "UPDATE phone_dispatch_attempts SET voice_outcome=?, updated_at=? WHERE id=?", (outcome, timestamp, attempt_id),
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
        db.execute(
            "UPDATE phone_dispatch_attempts SET status=?, sequence_number=?, updated_at=? WHERE id=?",
            (status, int(sequence), timestamp, attempt_id),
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
