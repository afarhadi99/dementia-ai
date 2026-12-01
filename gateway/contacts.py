"""Trusted contacts: people the household approves for the companion's "call someone" action."""

import re
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BeforeValidator, StringConstraints

from .household_store import HouseholdStore, Transaction, now, require_available
from .households import EDIT_ROLES, HouseholdRoute, Payload, Text80

MAX_CONTACTS = 5
E164 = re.compile(r"\+[1-9][0-9]{7,14}")


def phone_number(value: object) -> str:
    """Accept common US formats and international numbers; store E.164."""
    if not isinstance(value, str):
        raise ValueError("Enter a phone number.")
    digits = re.sub(r"[\s().-]", "", value.strip())
    if re.fullmatch(r"[0-9]{10}", digits):
        digits = "+1" + digits
    elif re.fullmatch(r"1[0-9]{10}", digits):
        digits = "+" + digits
    if not E164.fullmatch(digits):
        raise ValueError("Enter a phone number with its area code, for example +1 202 555 0143.")
    return digits


PhoneNumber = Annotated[str, StringConstraints(max_length=32), BeforeValidator(phone_number)]


class NewContact(Payload):
    name: Text80
    relationship: Text80
    phone: PhoneNumber


class ContactUpdate(Payload):
    name: Text80 | None = None
    relationship: Text80 | None = None
    phone: PhoneNumber | None = None


FIELDS = ["id", "name", "relationship", "phone"]


def household_contacts(db: Transaction, household_id: str) -> list[dict]:
    return list(db.trusted_contacts.find({"household_id": household_id}, FIELDS, sort=[("_id", 1)]))


def require_contact(db: Transaction, household_id: str, contact_id: str) -> dict:
    contact = db.trusted_contacts.find_one({"id": contact_id, "household_id": household_id}, FIELDS)
    if contact is None:
        raise HTTPException(404, "That contact isn’t available.")
    return contact


def create_contacts_router(store: HouseholdStore) -> APIRouter:
    router = APIRouter(prefix="/api/household/contacts", tags=["Trusted contacts"], route_class=HouseholdRoute)

    @router.post("", status_code=201)
    def add_contact(request: Request, body: NewContact) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            count = db.trusted_contacts.count_documents({"household_id": identity.household_id})
            require_available(count, MAX_CONTACTS, "Remove a contact before adding another.")
            contact_id, timestamp = uuid4().hex, now()
            db.trusted_contacts.insert_one({
                "id": contact_id, "household_id": identity.household_id, "name": body.name,
                "relationship": body.relationship, "phone": body.phone, "created_at": timestamp,
                "updated_at": timestamp,
            })
            return require_contact(db, identity.household_id, contact_id)

    @router.patch("/{contact_id}")
    def update_contact(request: Request, contact_id: str, body: ContactUpdate) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            require_contact(db, identity.household_id, contact_id)
            changes = body.model_dump(exclude_none=True)
            if changes:
                db.trusted_contacts.update_one(
                    {"id": contact_id, "household_id": identity.household_id},
                    {"$set": {**changes, "updated_at": now()}},
                )
            return require_contact(db, identity.household_id, contact_id)

    @router.delete("/{contact_id}", status_code=204)
    def remove_contact(request: Request, contact_id: str) -> Response:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            deleted = db.trusted_contacts.delete_one({"id": contact_id, "household_id": identity.household_id})
            if not deleted.deleted_count:
                raise HTTPException(404, "That contact isn’t available.")
        return Response(status_code=204)

    return router
