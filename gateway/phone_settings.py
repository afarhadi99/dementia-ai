"""Authenticated enrollment for a household's single participant phone line."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field, model_validator

from .household_store import PASSWORD_HASHER, HouseholdStore, now
from .households import HouseholdRoute, Payload
from .medications import ClockTime


class PhoneEnrollment(Payload):
    number: Annotated[str, Field(pattern=r"^\+[1-9][0-9]{1,14}$")]
    pin: Annotated[str, Field(pattern=r"^[0-9]{6}$", repr=False)]
    requested_calls: bool
    quiet_start: ClockTime
    quiet_end: ClockTime

    @model_validator(mode="after")
    def check_quiet_hours(self):
        if self.quiet_start == self.quiet_end:
            raise ValueError("Choose different times for quiet hours.")
        return self


def create_phone_settings_router(store: HouseholdStore):
    router = APIRouter(prefix="/api/household/phone", route_class=HouseholdRoute)

    def allowed(db, request, *, manage=False):
        identity = store.authorize(db, request)
        if identity.role == "device" and not store.sharing_enabled(db, identity.household_id):
            raise HTTPException(403, "Profile sharing is paused.")
        if manage and identity.role not in {"owner", "device"}:
            raise HTTPException(403, "Use the owner account or the participant’s paired device.")
        return identity

    @router.get("")
    def status(request: Request):
        from .phone_dispatch import recent_phone_calls

        with store.transaction() as db:
            identity = allowed(db, request)
            household = identity.household_id
            entry = db.phone_accounts.find_one({"household_id": household})
            number = entry["number"] if entry else None
            config = request.app.state.phone_config
            timezone = db.households.find_one({"id": household}, ["timezone"])["timezone"]
            return {
                "configured": config is not None,
                "companion_number": config.number if config else None,
                "outbound_available": bool(config and config.outbound_enabled and number in config.allowed_numbers),
                "can_manage": identity.role in {"owner", "device"},
                "number_last4": number[-4:] if number else None,
                "verified": bool(number and entry["verified"]),
                "requested_calls": bool(number and entry["requested_calls"]),
                "outbound": bool(number and entry["outbound"]),
                "quiet_start": entry["quiet_start"] if entry else "21:00",
                "quiet_end": entry["quiet_end"] if entry else "08:00",
                "timezone": timezone,
                "recent_calls": recent_phone_calls(db, household),
            }

    @router.put("")
    def enroll(body: PhoneEnrollment, request: Request):
        config = request.app.state.phone_config
        if config and body.number == config.number:
            raise HTTPException(422, "Enter the participant’s phone number.")
        with store.transaction() as db:
            allowed(db, request, manage=True)
        pin_hash = PASSWORD_HASHER.hash(body.pin)
        with store.transaction(write=True) as db:
            identity = allowed(db, request, manage=True)
            # A failed write aborts the MongoDB transaction, so the unique number is checked first.
            # Writers are serialized, so nothing can claim the number between the check and the write.
            taken = db.phone_accounts.find_one(
                {"number": body.number, "household_id": {"$ne": identity.household_id}}, ["household_id"],
            )
            if taken is not None:
                raise HTTPException(409, "This phone number cannot be linked to this household.")
            db.phone_accounts.update_one(
                {"household_id": identity.household_id},
                {"$set": {"number": body.number, "pin_hash": pin_hash, "verified": False, "outbound": False,
                          "requested_calls": body.requested_calls, "updated_at": now(),
                          "quiet_start": body.quiet_start, "quiet_end": body.quiet_end},
                 "$inc": {"revision": 1}},  # 1 for a new enrollment, otherwise the next generation.
                upsert=True,
            )
        return Response(status_code=204)

    @router.post("/pause")
    def pause(request: Request):
        with store.transaction(write=True) as db:
            identity = allowed(db, request)
            db.phone_accounts.update_one(
                {"household_id": identity.household_id, "$or": [{"outbound": True}, {"requested_calls": True}]},
                {"$set": {"outbound": False, "requested_calls": False, "updated_at": now()}, "$inc": {"revision": 1}},
            )
        return Response(status_code=204)

    @router.delete("")
    def unlink(request: Request):
        with store.transaction(write=True) as db:
            identity = allowed(db, request, manage=True)
            # Preserve the generation so re-enrollment cannot revive an old call's keypad challenge.
            db.phone_accounts.update_one(
                {"household_id": identity.household_id, "number": {"$ne": None}},
                {"$set": {"number": None, "pin_hash": None, "verified": False, "outbound": False,
                          "requested_calls": False, "updated_at": now(), "quiet_start": "21:00", "quiet_end": "08:00"},
                 "$inc": {"revision": 1}},
            )
        return Response(status_code=204)

    return router
