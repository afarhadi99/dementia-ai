"""Browser medication scheduling and delivery state, scoped to a household."""

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal, Self
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import (
    BeforeValidator,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from .household_store import now, require_available
from .households import (
    HouseholdIdentity,
    HouseholdRoute,
    HouseholdStore,
    Payload,
    Text80,
)

DELIVERY_WINDOW_SECONDS = 15 * 60
RECONCILIATION_PREVIOUS_DAYS = 7
MAX_SCHEDULES = 30
MANAGERS = ("owner", "caregiver")
ClockTime = Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
PositiveVersion = Annotated[int, Field(ge=1, le=2**31 - 1)]


def iso_date(value: object) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Choose a date in YYYY-MM-DD format.")
    return date.fromisoformat(value)


def approved_notice(value: object) -> Literal[True]:
    if value is not True:
        raise ValueError("Approve reminder delivery on shared companion devices.")
    return True


EffectiveDate = Annotated[date, BeforeValidator(iso_date)]


class ScheduleInput(Payload):
    name: Text80
    wording: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    times: Annotated[list[ClockTime], Field(min_length=1, max_length=8)]
    timezone: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None
    start_date: EffectiveDate
    end_date: EffectiveDate | None = None
    paused: bool = False
    quiet_start: ClockTime | None = None
    quiet_end: ClockTime | None = None

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError("Choose a valid time zone.") from None
        return value

    @field_validator("wording")
    @classmethod
    def nonempty_wording(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter the approved reminder wording.")
        return value

    @model_validator(mode="after")
    def valid_schedule(self) -> Self:
        if len(set(self.times)) != len(self.times):
            raise ValueError("Use each reminder time only once.")
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("The end date must be on or after the start date.")
        if (self.quiet_start is None) != (self.quiet_end is None):
            raise ValueError("Choose both quiet-hour times.")
        if self.quiet_start is not None and self.quiet_start == self.quiet_end:
            raise ValueError("Quiet hours need different start and end times.")
        return self


class CreateSchedule(ScheduleInput):
    paired_device_notice: Annotated[Literal[True], BeforeValidator(approved_notice)]


class UpdateSchedule(ScheduleInput):
    version: PositiveVersion


class OccurrenceAction(Payload):
    action: Literal["deliver", "acknowledge", "decline", "fail"]


@dataclass(frozen=True)
class Occurrence:
    id: str
    schedule_id: str
    schedule_version: int
    local_date: str
    local_time: str
    due_at: int
    timezone: str
    name: str
    wording: str
    scheduled_quiet: bool

    def response(self, status: str, *, actionable: bool = False) -> dict:
        return {"id": self.id, "schedule_id": self.schedule_id, "name": self.name, "wording": self.wording,
                "time": self.local_time, "due_at": self.due_at, "timezone": self.timezone,
                "status": status, "actionable": actionable}


CURRENT_SCHEDULES = """
    SELECT s.id, s.timezone, v.* FROM medication_schedules AS s JOIN medication_schedule_versions AS v
        ON v.schedule_id = s.id AND v.version = s.current_version
    WHERE s.household_id = ? AND s.cancelled_at IS NULL
"""
RECORDED_OCCURRENCES = """
    SELECT o.*, s.timezone, v.name, v.wording FROM medication_occurrences AS o
    JOIN medication_schedules AS s ON s.id = o.schedule_id
    JOIN medication_schedule_versions AS v ON v.schedule_id = o.schedule_id AND v.version = o.schedule_version
    WHERE s.household_id = ?
"""


def household_details(db: sqlite3.Connection, identity: HouseholdIdentity) -> sqlite3.Row:
    return db.execute("SELECT timezone, setup_mode FROM households WHERE id = ?", (identity.household_id,)).fetchone()


def participant_allowed(identity: HouseholdIdentity, setup_mode: str, sharing: bool) -> bool:
    return sharing and (identity.role == "device" or (identity.role == "owner" and setup_mode == "self"))


def require_participant(store: HouseholdStore, db: sqlite3.Connection, request: Request) -> HouseholdIdentity:
    identity = store.authorize(db, request)
    household = household_details(db, identity)
    if not participant_allowed(identity, household["setup_mode"], store.sharing_enabled(db, identity.household_id)):
        raise HTTPException(403, "Only the participant or their shared companion device can respond to a reminder.")
    return identity


def select_schedule(db: sqlite3.Connection, household_id: str, schedule_id: str) -> sqlite3.Row | None:
    return db.execute(CURRENT_SCHEDULES + " AND s.id = ?", (household_id, schedule_id)).fetchone()


def require_schedule(db: sqlite3.Connection, identity: HouseholdIdentity, schedule_id: str, version: int) -> sqlite3.Row:
    current = select_schedule(db, identity.household_id, schedule_id)
    if current is None:
        raise HTTPException(404, "That schedule isn’t available.")
    if current["version"] != version:
        raise HTTPException(409, "This schedule changed. Refresh it and try again.")
    return current


def schedule_response(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"], "version": row["version"], "name": row["name"], "wording": row["wording"],
        "times": json.loads(row["times_json"]), "timezone": row["timezone"], "start_date": row["start_date"],
        "end_date": row["end_date"], "paused": bool(row["paused"]), "quiet_start": row["quiet_start"],
        "quiet_end": row["quiet_end"],
    }


def record_revision(db: sqlite3.Connection, schedule_id: str, version: int, body: ScheduleInput,
                    actor: HouseholdIdentity, timestamp: int) -> None:
    db.execute(
        """INSERT INTO medication_schedule_versions (
               schedule_id, version, name, wording, times_json, start_date, end_date, paused, quiet_start, quiet_end,
               authored_at, authored_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (schedule_id, version, body.name, body.wording, json.dumps(sorted(body.times)), body.start_date.isoformat(),
         body.end_date.isoformat() if body.end_date is not None else None, body.paused, body.quiet_start,
         body.quiet_end, timestamp, actor.account_id),
    )
    db.execute("UPDATE medication_schedules SET current_version = ? WHERE id = ?", (version, schedule_id))


def in_quiet_hours(wall_time: str, schedule: sqlite3.Row) -> bool:
    start, end = schedule["quiet_start"], schedule["quiet_end"]
    if start is None:
        return False
    return start <= wall_time < end if start < end else wall_time >= start or wall_time < end


def wall_clock_timestamp(day: date, wall_time: str, zone: ZoneInfo) -> int | None:
    local = datetime.combine(day, time.fromisoformat(wall_time))
    # The first fold is the earlier occurrence. A missing wall time cannot round-trip.
    timestamp = int(local.replace(tzinfo=zone, fold=0).timestamp())
    return timestamp if datetime.fromtimestamp(timestamp, zone).replace(tzinfo=None) == local else None


def planned_for_day(schedule: sqlite3.Row, day: date, zone: ZoneInfo) -> Iterator[Occurrence]:
    if schedule["paused"]:
        return
    local_date = day.isoformat()
    if local_date < schedule["start_date"] or (schedule["end_date"] and local_date > schedule["end_date"]):
        return
    for wall_time in json.loads(schedule["times_json"]):
        due_at = wall_clock_timestamp(day, wall_time, zone)
        if due_at is None or due_at < schedule["authored_at"]:
            continue
        key = f"{schedule['id']}:{schedule['version']}:{local_date}:{wall_time}"
        yield Occurrence(hashlib.sha256(key.encode("ascii")).hexdigest()[:32], schedule["id"], schedule["version"],
                         local_date, wall_time, due_at, schedule["timezone"], schedule["name"], schedule["wording"],
                         in_quiet_hours(wall_time, schedule))


def currently_visible(schedule: sqlite3.Row, timestamp: int) -> Iterator[Occurrence]:
    zone = ZoneInfo(schedule["timezone"])
    today = datetime.fromtimestamp(timestamp, zone).date()
    yield from planned_for_day(schedule, today, zone)
    for item in planned_for_day(schedule, today - timedelta(days=1), zone):
        if not item.scheduled_quiet and delivery_window_open(item, timestamp):
            yield item


def from_record(row: sqlite3.Row) -> Occurrence:
    return Occurrence(row["id"], row["schedule_id"], row["schedule_version"], row["local_date"], row["local_time"],
                      row["due_at"], row["timezone"], row["name"], row["wording"], row["status"] == "quiet")


def logical_slot(item: Occurrence) -> tuple[str, str, str]:
    return item.schedule_id, item.local_date, item.local_time


def delivery_window_open(item: Occurrence, timestamp: int) -> bool:
    return item.due_at <= timestamp < item.due_at + DELIVERY_WINDOW_SECONDS


def status_for(item: Occurrence, schedule: sqlite3.Row, timestamp: int) -> str:
    if item.scheduled_quiet:
        return "quiet"
    if timestamp < item.due_at:
        return "upcoming"
    if not delivery_window_open(item, timestamp):
        return "unanswered"
    wall_time = datetime.fromtimestamp(timestamp, ZoneInfo(item.timezone)).strftime("%H:%M")
    return "quiet" if in_quiet_hours(wall_time, schedule) else "due"


def actionable(item: Occurrence, schedule: sqlite3.Row | None, timestamp: int) -> bool:
    return (
        schedule is not None and not schedule["paused"] and schedule["version"] == item.schedule_version
        and status_for(item, schedule, timestamp) == "due"
    )


def save_event(db: sqlite3.Connection, occurrence_id: str, status: str, timestamp: int,
               actor: tuple[str, str | None] = ("system", None)) -> None:
    db.execute("UPDATE medication_occurrences SET status = ? WHERE id = ?", (status, occurrence_id))
    db.execute(
        """INSERT INTO medication_occurrence_events (occurrence_id, status, recorded_at, actor_role, actor_id)
           VALUES (?, ?, ?, ?, ?)""", (occurrence_id, status, timestamp, *actor),
    )


def record_occurrence(db: sqlite3.Connection, item: Occurrence, status: str, timestamp: int,
                      actor: tuple[str, str | None] = ("system", None)) -> None:
    db.execute(
        """INSERT INTO medication_occurrences (id, schedule_id, schedule_version, local_date, local_time, due_at, status)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (item.id, item.schedule_id, item.schedule_version, item.local_date, item.local_time, item.due_at, status),
    )
    save_event(db, item.id, status, timestamp, actor)


def expire_deliveries(db: sqlite3.Connection, household_id: str, timestamp: int) -> None:
    pending = db.execute(
        """SELECT o.id FROM medication_occurrences AS o JOIN medication_schedules AS s ON s.id = o.schedule_id
           WHERE s.household_id = ? AND o.status = 'delivered' AND o.due_at <= ?""",
        (household_id, timestamp - DELIVERY_WINDOW_SECONDS),
    ).fetchall()
    for row in pending:
        save_event(db, row["id"], "unanswered", timestamp)


def reconcile_schedule(db: sqlite3.Connection, schedule: sqlite3.Row, timestamp: int) -> None:
    """Record closed slots in a bounded lookback without creating past deliveries."""
    if schedule["paused"]:
        return
    zone = ZoneInfo(schedule["timezone"])
    today = datetime.fromtimestamp(timestamp, zone).date()
    start = max(today - timedelta(days=RECONCILIATION_PREVIOUS_DAYS), date.fromisoformat(schedule["start_date"]),
                datetime.fromtimestamp(schedule["authored_at"], zone).date())
    end = min(today, date.fromisoformat(schedule["end_date"])) if schedule["end_date"] else today
    revision = (schedule["id"], schedule["version"])
    checkpoint = db.execute(
        "SELECT closed_through FROM medication_revision_checkpoints WHERE schedule_id = ? AND schedule_version = ?", revision,
    ).fetchone()
    if checkpoint:
        start = max(start, date.fromisoformat(checkpoint["closed_through"]) + timedelta(days=1))
    if start > end:
        return
    existing = {(row["local_date"], row["local_time"]) for row in db.execute(
        "SELECT local_date, local_time FROM medication_occurrences WHERE schedule_id = ? AND local_date BETWEEN ? AND ?",
        (schedule["id"], start.isoformat(), end.isoformat()),
    )}
    last_closed = None
    preceding_days_closed = True
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        for item in planned_for_day(schedule, day, zone):
            if (item.local_date, item.local_time) in existing:
                continue
            if item.scheduled_quiet and item.due_at <= timestamp:
                record_occurrence(db, item, "quiet", timestamp)
            elif item.due_at + DELIVERY_WINDOW_SECONDS <= timestamp:
                record_occurrence(db, item, "unanswered", timestamp)
            else:
                preceding_days_closed = False
        if preceding_days_closed:
            last_closed = day
    if last_closed is not None:
        db.execute(
            """INSERT INTO medication_revision_checkpoints (schedule_id, schedule_version, closed_through) VALUES (?, ?, ?)
               ON CONFLICT(schedule_id, schedule_version) DO UPDATE SET closed_through = excluded.closed_through""",
            (*revision, last_closed.isoformat()),
        )


def today_occurrences(db: sqlite3.Connection, household_id: str, timestamp: int, participant: bool) -> list[dict]:
    expire_deliveries(db, household_id, timestamp)
    schedules = {row["id"]: row for row in db.execute(CURRENT_SCHEDULES, (household_id,))}
    for schedule in schedules.values():
        reconcile_schedule(db, schedule, timestamp)
    utc_day = datetime.fromtimestamp(timestamp, UTC).date()
    recorded = db.execute(RECORDED_OCCURRENCES + " AND o.local_date BETWEEN ? AND ?", (
        household_id, (utc_day - timedelta(days=1)).isoformat(), (utc_day + timedelta(days=1)).isoformat(),
    ))
    items: dict[tuple[str, str, str], dict] = {}
    for row in recorded:
        item = from_record(row)
        schedule_day = datetime.fromtimestamp(timestamp, ZoneInfo(item.timezone)).date().isoformat()
        if item.local_date == schedule_day or (row["status"] != "quiet" and delivery_window_open(item, timestamp)):
            can_respond = (
                participant and row["status"] == "delivered"
                and actionable(item, schedules.get(item.schedule_id), timestamp)
                and (claim := delivery_actor(db, item.id)) is not None and claim["actor_role"] != "phone"
            )
            items[logical_slot(item)] = item.response(row["status"], actionable=can_respond)

    for schedule in schedules.values():
        for item in currently_visible(schedule, timestamp):
            key = logical_slot(item)
            if key in items:
                continue
            status = status_for(item, schedule, timestamp)
            items[key] = item.response(status, actionable=participant and status == "due")
    return sorted(items.values(), key=lambda item: (item["due_at"], item["schedule_id"]))


def actor_for(db: sqlite3.Connection, identity: HouseholdIdentity) -> tuple[str, str]:
    actor_id = identity.account_id
    if actor_id is None:
        actor_id = db.execute("SELECT id FROM devices WHERE household_id = ? AND token_hash = ?",
                              (identity.household_id, identity.token_hash)).fetchone()["id"]
    return identity.role, actor_id


def delivery_actor(db: sqlite3.Connection, occurrence_id: str) -> sqlite3.Row | None:
    return db.execute(
        """SELECT actor_role, actor_id FROM medication_occurrence_events
           WHERE occurrence_id = ? AND status = 'delivered' ORDER BY id LIMIT 1""", (occurrence_id,),
    ).fetchone()


def require_current_delivery(db: sqlite3.Connection, identity: HouseholdIdentity, row: sqlite3.Row,
                             timestamp: int) -> Occurrence:
    item = from_record(row)
    current = select_schedule(db, identity.household_id, item.schedule_id)
    if row["status"] != "delivered" or not actionable(item, current, timestamp):
        raise HTTPException(409, "This reminder is no longer active.")
    claim = delivery_actor(db, item.id)
    if claim is None or claim["actor_role"] == "phone":
        raise HTTPException(409, "This reminder is not active on this companion.")
    return item


@dataclass(frozen=True)
class ReminderSpeech:
    wording: str
    sharing_revision: int


def read_delivered_speech(store: HouseholdStore, request: Request, occurrence_id: str) -> ReminderSpeech:
    with store.transaction() as db:
        identity = require_participant(store, db, request)
        row = db.execute(RECORDED_OCCURRENCES + " AND o.id = ?", (identity.household_id, occurrence_id)).fetchone()
        if row is None:
            raise HTTPException(404, "That reminder isn’t available.")
        item = require_current_delivery(db, identity, row, now())
        grant = store.latest_consent(db, identity.household_id)
        return ReminderSpeech(item.wording, grant["id"])


def complete_action(db: sqlite3.Connection, identity: HouseholdIdentity, occurrence_id: str,
                    action: str, timestamp: int) -> None:
    row = db.execute(RECORDED_OCCURRENCES + " AND o.id = ?", (identity.household_id, occurrence_id)).fetchone()
    if row is None:
        for schedule in db.execute(CURRENT_SCHEDULES, (identity.household_id,)):
            for item in currently_visible(schedule, timestamp):
                if item.id != occurrence_id:
                    continue
                if action != "deliver":
                    raise HTTPException(409, "This reminder hasn’t been delivered.")
                previous = db.execute(
                    "SELECT id FROM medication_occurrences WHERE schedule_id = ? AND local_date = ? AND local_time = ?",
                    logical_slot(item),
                ).fetchone()
                if previous is not None or not actionable(item, schedule, timestamp):
                    raise HTTPException(409, "This reminder is no longer available to deliver.")
                record_occurrence(db, item, "delivered", timestamp, actor_for(db, identity))
                return
    if row is None:
        raise HTTPException(404, "That reminder isn’t available.")
    if action == "deliver":
        raise HTTPException(409, "This reminder has already been claimed or closed.")
    require_current_delivery(db, identity, row, timestamp)
    actor = actor_for(db, identity)
    if action == "fail":
        claim = delivery_actor(db, occurrence_id)
        if claim is None or tuple(claim) != actor:
            raise HTTPException(409, "Only the device that delivered this reminder can report a playback failure.")
    save_event(db, occurrence_id, {"acknowledge": "acknowledged", "decline": "declined", "fail": "failed"}[action],
               timestamp, actor)


def create_medication_router(store: HouseholdStore) -> APIRouter:
    router = APIRouter(prefix="/api/household/medications", tags=["Medication reminders"], route_class=HouseholdRoute)

    @router.get("")
    def list_schedules(request: Request) -> dict:
        with store.transaction() as db:
            identity = store.authorize(db, request, *MANAGERS)
            rows = db.execute(CURRENT_SCHEDULES + " ORDER BY v.name, s.id", (identity.household_id,))
            return {"timezone": household_details(db, identity)["timezone"],
                    "schedules": [schedule_response(row) for row in rows]}

    @router.post("", status_code=201)
    def create_schedule(request: Request, body: CreateSchedule) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *MANAGERS)
            count = db.execute(
                "SELECT count(*) FROM medication_schedules WHERE household_id = ? AND cancelled_at IS NULL",
                (identity.household_id,),
            ).fetchone()[0]
            require_available(count, MAX_SCHEDULES, "Cancel an existing schedule before creating another.")
            schedule_id, timestamp = uuid4().hex, now()
            timezone = body.timezone or household_details(db, identity)["timezone"]
            db.execute(
                """INSERT INTO medication_schedules (id, household_id, timezone, current_version, notice_recorded_at,
                   notice_recorded_by) VALUES (?, ?, ?, 1, ?, ?)""",
                (schedule_id, identity.household_id, timezone, timestamp, identity.account_id),
            )
            record_revision(db, schedule_id, 1, body, identity, timestamp)
            return schedule_response(select_schedule(db, identity.household_id, schedule_id))

    @router.get("/today")
    def today(request: Request) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request)
            sharing = store.sharing_enabled(db, identity.household_id)
            if identity.role == "device" and not sharing:
                raise HTTPException(403, "Reminders aren’t shared with this device.")
            household = household_details(db, identity)
            participant = participant_allowed(identity, household["setup_mode"], sharing)
            timestamp = now()
            return {"items": today_occurrences(db, identity.household_id, timestamp, participant), "server_now": timestamp}

    @router.post("/occurrences/{occurrence_id}/action", status_code=204)
    def apply_action(request: Request, occurrence_id: str, body: OccurrenceAction) -> Response:
        with store.transaction(write=True) as db:
            identity = require_participant(store, db, request)
            complete_action(db, identity, occurrence_id, body.action, now())
        return Response(status_code=204)

    @router.put("/{schedule_id}")
    def update_schedule(request: Request, schedule_id: str, body: UpdateSchedule) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *MANAGERS)
            current = require_schedule(db, identity, schedule_id, body.version)
            if body.timezone and body.timezone != current["timezone"]:
                raise HTTPException(422, "The time zone is fixed for this schedule.")
            timestamp = now()
            expire_deliveries(db, identity.household_id, timestamp)
            reconcile_schedule(db, current, timestamp)
            record_revision(db, schedule_id, body.version + 1, body, identity, timestamp)
            return schedule_response(select_schedule(db, identity.household_id, schedule_id))

    @router.delete("/{schedule_id}", status_code=204)
    def cancel_schedule(request: Request, schedule_id: str, version: Annotated[int, Query(ge=1)]) -> Response:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *MANAGERS)
            current = require_schedule(db, identity, schedule_id, version)
            timestamp = now()
            expire_deliveries(db, identity.household_id, timestamp)
            reconcile_schedule(db, current, timestamp)
            db.execute("UPDATE medication_schedules SET cancelled_at = ?, cancelled_by = ? WHERE id = ?",
                       (timestamp, identity.account_id, schedule_id))
        return Response(status_code=204)

    return router
