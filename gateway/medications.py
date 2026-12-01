"""Browser medication scheduling and delivery state, scoped to a household."""

import hashlib
import json
import re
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
from pymongo import ASCENDING

from .household_store import Document, Transaction, now, require_available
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


def _versions(db: Transaction, revisions: set[tuple[str, int]]) -> dict[tuple[str, int], Document]:
    if not revisions:
        return {}
    rows = db.medication_schedule_versions.find(
        {"$or": [{"schedule_id": schedule_id, "version": version} for schedule_id, version in sorted(revisions)]},
    )
    return {(row["schedule_id"], row["version"]): row for row in rows}


def current_schedules(db: Transaction, household_id: str, schedule_id: str | None = None) -> list[Document]:
    """Non-cancelled schedules merged with their current version, in creation order.

    Each row has the version fields plus the schedule ``id`` and ``timezone``.
    """
    query: Document = {"household_id": household_id, "cancelled_at": None}
    if schedule_id is not None:
        query["id"] = schedule_id
    schedules = list(db.medication_schedules.find(
        query, ["id", "timezone", "current_version"], sort=[("_id", ASCENDING)],
    ))
    versions = _versions(db, {(row["id"], row["current_version"]) for row in schedules})
    return [
        {**versions[revision], "id": row["id"], "timezone": row["timezone"]}
        for row in schedules if (revision := (row["id"], row["current_version"])) in versions
    ]


def recorded_occurrences(db: Transaction, household_id: str, query: Document | None = None) -> list[Document]:
    """Occurrences of the household's schedules, cancelled ones included, with the wording they were recorded under.

    Each row has the occurrence fields plus the schedule ``timezone`` and the recorded version's ``name`` and
    ``wording``. ``query`` further filters ``medication_occurrences``.
    """
    timezones = {row["id"]: row["timezone"] for row in db.medication_schedules.find(
        {"household_id": household_id}, ["id", "timezone"],
    )}
    if not timezones:
        return []
    scope: Document = {"schedule_id": {"$in": list(timezones)}}
    rows = list(db.medication_occurrences.find(
        {"$and": [scope, query]} if query else scope, sort=[("_id", ASCENDING)],
    ))
    versions = _versions(db, {(row["schedule_id"], row["schedule_version"]) for row in rows})
    result = []
    for row in rows:
        version = versions.get((row["schedule_id"], row["schedule_version"]))
        if version is not None:
            result.append({**row, "timezone": timezones[row["schedule_id"]], "name": version["name"],
                           "wording": version["wording"]})
    return result


def recorded_occurrence(db: Transaction, household_id: str, occurrence_id: str) -> Document | None:
    rows = recorded_occurrences(db, household_id, {"id": occurrence_id})
    return rows[0] if rows else None


def household_details(db: Transaction, identity: HouseholdIdentity) -> Document:
    return db.households.find_one({"id": identity.household_id}, ["timezone", "setup_mode"])


def participant_allowed(identity: HouseholdIdentity, setup_mode: str, sharing: bool) -> bool:
    return sharing and (identity.role == "device" or (identity.role == "owner" and setup_mode == "self"))


def require_participant(store: HouseholdStore, db: Transaction, request: Request) -> HouseholdIdentity:
    identity = store.authorize(db, request)
    household = household_details(db, identity)
    if not participant_allowed(identity, household["setup_mode"], store.sharing_enabled(db, identity.household_id)):
        raise HTTPException(403, "Only the participant or their shared companion device can respond to a reminder.")
    return identity


def select_schedule(db: Transaction, household_id: str, schedule_id: str) -> Document | None:
    rows = current_schedules(db, household_id, schedule_id)
    return rows[0] if rows else None


def require_schedule(db: Transaction, identity: HouseholdIdentity, schedule_id: str, version: int) -> Document:
    current = select_schedule(db, identity.household_id, schedule_id)
    if current is None:
        raise HTTPException(404, "That schedule isn’t available.")
    if current["version"] != version:
        raise HTTPException(409, "This schedule changed. Refresh it and try again.")
    return current


def schedule_response(row: Document) -> dict:
    return {
        "id": row["id"], "version": row["version"], "name": row["name"], "wording": row["wording"],
        "times": json.loads(row["times_json"]), "timezone": row["timezone"], "start_date": row["start_date"],
        "end_date": row["end_date"], "paused": bool(row["paused"]), "quiet_start": row["quiet_start"],
        "quiet_end": row["quiet_end"],
    }


def record_revision(db: Transaction, schedule_id: str, version: int, body: ScheduleInput,
                    actor: HouseholdIdentity, timestamp: int) -> None:
    db.medication_schedule_versions.insert_one({
        "schedule_id": schedule_id, "version": version, "name": body.name, "wording": body.wording,
        "times_json": json.dumps(sorted(body.times)), "start_date": body.start_date.isoformat(),
        "end_date": body.end_date.isoformat() if body.end_date is not None else None, "paused": bool(body.paused),
        "quiet_start": body.quiet_start, "quiet_end": body.quiet_end, "authored_at": timestamp,
        "authored_by": actor.account_id,
    })
    db.medication_schedules.update_one({"id": schedule_id}, {"$set": {"current_version": version}})


def in_quiet_hours(wall_time: str, schedule: Document) -> bool:
    start, end = schedule["quiet_start"], schedule["quiet_end"]
    if start is None:
        return False
    return start <= wall_time < end if start < end else wall_time >= start or wall_time < end


def wall_clock_timestamp(day: date, wall_time: str, zone: ZoneInfo) -> int | None:
    local = datetime.combine(day, time.fromisoformat(wall_time))
    # The first fold is the earlier occurrence. A missing wall time cannot round-trip.
    timestamp = int(local.replace(tzinfo=zone, fold=0).timestamp())
    return timestamp if datetime.fromtimestamp(timestamp, zone).replace(tzinfo=None) == local else None


def planned_for_day(schedule: Document, day: date, zone: ZoneInfo) -> Iterator[Occurrence]:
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


def currently_visible(schedule: Document, timestamp: int) -> Iterator[Occurrence]:
    zone = ZoneInfo(schedule["timezone"])
    today = datetime.fromtimestamp(timestamp, zone).date()
    yield from planned_for_day(schedule, today, zone)
    for item in planned_for_day(schedule, today - timedelta(days=1), zone):
        if not item.scheduled_quiet and delivery_window_open(item, timestamp):
            yield item


def from_record(row: Document) -> Occurrence:
    return Occurrence(row["id"], row["schedule_id"], row["schedule_version"], row["local_date"], row["local_time"],
                      row["due_at"], row["timezone"], row["name"], row["wording"], row["status"] == "quiet")


def logical_slot(item: Occurrence) -> tuple[str, str, str]:
    return item.schedule_id, item.local_date, item.local_time


def delivery_window_open(item: Occurrence, timestamp: int) -> bool:
    return item.due_at <= timestamp < item.due_at + DELIVERY_WINDOW_SECONDS


def status_for(item: Occurrence, schedule: Document, timestamp: int) -> str:
    if item.scheduled_quiet:
        return "quiet"
    if timestamp < item.due_at:
        return "upcoming"
    if not delivery_window_open(item, timestamp):
        return "unanswered"
    wall_time = datetime.fromtimestamp(timestamp, ZoneInfo(item.timezone)).strftime("%H:%M")
    return "quiet" if in_quiet_hours(wall_time, schedule) else "due"


def actionable(item: Occurrence, schedule: Document | None, timestamp: int) -> bool:
    return (
        schedule is not None and not schedule["paused"] and schedule["version"] == item.schedule_version
        and status_for(item, schedule, timestamp) == "due"
    )


def save_event(db: Transaction, occurrence_id: str, status: str, timestamp: int,
               actor: tuple[str, str | None] = ("system", None)) -> None:
    actor_role, actor_id = actor
    db.medication_occurrences.update_one({"id": occurrence_id}, {"$set": {"status": status}})
    db.medication_occurrence_events.insert_one({
        "occurrence_id": occurrence_id, "status": status, "recorded_at": timestamp, "actor_role": actor_role,
        "actor_id": actor_id,
    })


def record_occurrence(db: Transaction, item: Occurrence, status: str, timestamp: int,
                      actor: tuple[str, str | None] = ("system", None)) -> None:
    db.medication_occurrences.insert_one({
        "id": item.id, "schedule_id": item.schedule_id, "schedule_version": item.schedule_version,
        "local_date": item.local_date, "local_time": item.local_time, "due_at": item.due_at, "status": status,
    })
    save_event(db, item.id, status, timestamp, actor)


def expire_deliveries(db: Transaction, household_id: str, timestamp: int) -> None:
    schedule_ids = [row["id"] for row in db.medication_schedules.find({"household_id": household_id}, ["id"])]
    pending = list(db.medication_occurrences.find(
        {"schedule_id": {"$in": schedule_ids}, "status": "delivered",
         "due_at": {"$lte": timestamp - DELIVERY_WINDOW_SECONDS}},
        ["id"], sort=[("_id", ASCENDING)],
    ))
    for row in pending:
        save_event(db, row["id"], "unanswered", timestamp)


def reconcile_schedule(db: Transaction, schedule: Document, timestamp: int) -> None:
    """Record closed slots in a bounded lookback without creating past deliveries."""
    if schedule["paused"]:
        return
    zone = ZoneInfo(schedule["timezone"])
    today = datetime.fromtimestamp(timestamp, zone).date()
    start = max(today - timedelta(days=RECONCILIATION_PREVIOUS_DAYS), date.fromisoformat(schedule["start_date"]),
                datetime.fromtimestamp(schedule["authored_at"], zone).date())
    end = min(today, date.fromisoformat(schedule["end_date"])) if schedule["end_date"] else today
    revision = {"schedule_id": schedule["id"], "schedule_version": schedule["version"]}
    checkpoint = db.medication_revision_checkpoints.find_one(revision, ["closed_through"])
    if checkpoint:
        start = max(start, date.fromisoformat(checkpoint["closed_through"]) + timedelta(days=1))
    if start > end:
        return
    existing = {(row["local_date"], row["local_time"]) for row in db.medication_occurrences.find(
        {"schedule_id": schedule["id"], "local_date": {"$gte": start.isoformat(), "$lte": end.isoformat()}},
        ["local_date", "local_time"],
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
        db.medication_revision_checkpoints.update_one(
            revision, {"$set": {"closed_through": last_closed.isoformat()}}, upsert=True,
        )


def today_occurrences(db: Transaction, household_id: str, timestamp: int, participant: bool) -> list[dict]:
    expire_deliveries(db, household_id, timestamp)
    schedules = {row["id"]: row for row in current_schedules(db, household_id)}
    for schedule in schedules.values():
        reconcile_schedule(db, schedule, timestamp)
    utc_day = datetime.fromtimestamp(timestamp, UTC).date()
    recorded = recorded_occurrences(db, household_id, {"local_date": {
        "$gte": (utc_day - timedelta(days=1)).isoformat(), "$lte": (utc_day + timedelta(days=1)).isoformat(),
    }})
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


def actor_for(db: Transaction, identity: HouseholdIdentity) -> tuple[str, str]:
    actor_id = identity.account_id
    if actor_id is None:
        actor_id = db.devices.find_one(
            {"household_id": identity.household_id, "token_hash": identity.token_hash}, ["id"],
        )["id"]
    return identity.role, actor_id


def delivery_actor(db: Transaction, occurrence_id: str) -> Document | None:
    """The actor of the earliest delivery event, as ``{"actor_role": ..., "actor_id": ...}``."""
    return db.medication_occurrence_events.find_one(
        {"occurrence_id": occurrence_id, "status": "delivered"}, ["actor_role", "actor_id"],
        sort=[("_id", ASCENDING)],
    )


def require_current_delivery(db: Transaction, identity: HouseholdIdentity, row: Document,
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
        row = recorded_occurrence(db, identity.household_id, occurrence_id)
        if row is None:
            raise HTTPException(404, "That reminder isn’t available.")
        item = require_current_delivery(db, identity, row, now())
        grant = store.latest_consent(db, identity.household_id)
        return ReminderSpeech(item.wording, grant["id"])


def complete_action(db: Transaction, identity: HouseholdIdentity, occurrence_id: str,
                    action: str, timestamp: int) -> None:
    row = recorded_occurrence(db, identity.household_id, occurrence_id)
    if row is None:
        for schedule in current_schedules(db, identity.household_id):
            for item in currently_visible(schedule, timestamp):
                if item.id != occurrence_id:
                    continue
                if action != "deliver":
                    raise HTTPException(409, "This reminder hasn’t been delivered.")
                schedule_id, local_date, local_time = logical_slot(item)
                previous = db.medication_occurrences.find_one(
                    {"schedule_id": schedule_id, "local_date": local_date, "local_time": local_time}, ["id"],
                )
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
        if claim is None or (claim["actor_role"], claim["actor_id"]) != actor:
            raise HTTPException(409, "Only the device that delivered this reminder can report a playback failure.")
    save_event(db, occurrence_id, {"acknowledge": "acknowledged", "decline": "declined", "fail": "failed"}[action],
               timestamp, actor)


def create_medication_router(store: HouseholdStore) -> APIRouter:
    router = APIRouter(prefix="/api/household/medications", tags=["Medication reminders"], route_class=HouseholdRoute)

    @router.get("")
    def list_schedules(request: Request) -> dict:
        with store.transaction() as db:
            identity = store.authorize(db, request, *MANAGERS)
            rows = sorted(current_schedules(db, identity.household_id), key=lambda row: (row["name"], row["id"]))
            return {"timezone": household_details(db, identity)["timezone"],
                    "schedules": [schedule_response(row) for row in rows]}

    @router.post("", status_code=201)
    def create_schedule(request: Request, body: CreateSchedule) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *MANAGERS)
            count = db.medication_schedules.count_documents(
                {"household_id": identity.household_id, "cancelled_at": None},
            )
            require_available(count, MAX_SCHEDULES, "Cancel an existing schedule before creating another.")
            schedule_id, timestamp = uuid4().hex, now()
            timezone = body.timezone or household_details(db, identity)["timezone"]
            db.medication_schedules.insert_one({
                "id": schedule_id, "household_id": identity.household_id, "timezone": timezone, "current_version": 1,
                "notice_recorded_at": timestamp, "notice_recorded_by": identity.account_id, "cancelled_at": None,
                "cancelled_by": None,
            })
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
            db.medication_schedules.update_one(
                {"id": schedule_id}, {"$set": {"cancelled_at": timestamp, "cancelled_by": identity.account_id}},
            )
        return Response(status_code=204)

    return router
