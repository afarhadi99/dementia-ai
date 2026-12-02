"""Account, setup, sharing, and companion-device HTTP endpoints."""

import asyncio
import os
import re
from io import BytesIO
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bson.binary import Binary
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator
from starlette.requests import ClientDisconnect

from .household_store import (
    ACCOUNT_SESSION_SECONDS,
    COOKIE_NAME,
    DEVICE_SESSION_SECONDS,
    MAX_FAMILY_ENTRIES,
    HouseholdIdentity,
    HouseholdStore,
    now,
    require_available,
)

__all__ = [
    "HouseholdIdentity", "HouseholdStore", "check_mutation", "create_household_router",
]

MAX_JSON_BYTES = 32 * 1024
MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PHOTO_PIXELS = 24_000_000
PHOTO_WORKERS = BoundedSemaphore(2)
NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
EDIT_ROLES = ("owner", "caregiver")
Text80 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Caption = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Password = Annotated[str, StringConstraints(min_length=12, max_length=128)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
TimeZone = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=254)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Payload):
    email: Email
    password: Password

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Enter an email address.")
        return value


class ProfileUpdate(Payload):
    preferred_name: Text80 | None = None
    timezone: TimeZone | None = None
    form_of_address: Text80 | None = None

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError("Choose a valid time zone.") from None
        return value


class Registration(Credentials, ProfileUpdate):
    preferred_name: Text80
    timezone: TimeZone
    setup_mode: Literal["self", "assisted"]
    consent: bool = False


class ConsentUpdate(Payload):
    consent: bool


class NewFamilyEntry(Payload):
    name: Text80
    relationship: Text80
    caption: Caption = ""


class FamilyUpdate(Payload):
    name: Text80 | None = None
    relationship: Text80 | None = None
    caption: Caption | None = None


class PairingRequest(Payload):
    label: Text80


class CodeRequest(Payload):
    code: Code


class AccountCodeRequest(Credentials):
    code: Code


def check_mutation(request: Request) -> None:
    if request.headers.get("x-companion-request") != "1":
        raise HTTPException(403, "Please open the companion app and try again.")
    site = request.headers.get("sec-fetch-site")
    origin = request.headers.get("origin")
    expected = os.getenv("HOUSEHOLD_ALLOWED_ORIGIN", "").strip().rstrip("/")
    if site and site != "same-origin":
        raise HTTPException(403, "This request must come from the companion app.")
    if origin:
        forwarded_host = request.headers.get("x-forwarded-host")
        valid = {f"{request.url.scheme}://{request.url.netloc}"}
        if forwarded_host:
            proto = request.headers.get("x-forwarded-proto", request.url.scheme)
            valid.add(f"{proto}://{forwarded_host}")
        if not (origin == expected if expected else origin in valid or site == "same-origin"):
            raise HTTPException(403, "This request must come from the companion app.")


class HouseholdRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()
        is_photo = self.path.endswith("/photo")

        async def protected(request: Request) -> Response:
            try:
                if request.method in {"POST", "PATCH", "PUT", "DELETE"}:
                    check_mutation(request)
                    if not is_photo:
                        received = 0

                        async def limited_receive():
                            nonlocal received
                            message = await request.receive()
                            received += len(message.get("body", b""))
                            if received > MAX_JSON_BYTES:
                                raise HTTPException(413, "The request is too large.")
                            return message

                        response = await handle(Request(request.scope, limited_receive))
                    else:
                        response = await handle(request)
                else:
                    response = await handle(request)
            except RequestValidationError:
                response = JSONResponse({"detail": "Check the information and try again."}, status_code=422)
            except HTTPException as error:
                response = JSONResponse({"detail": error.detail}, status_code=error.status_code, headers=error.headers)
            response.headers.update(NO_STORE)
            return response

        return protected


def secure_cookie(request: Request) -> bool:
    return request.url.scheme == "https" or os.getenv("HOUSEHOLD_SECURE_COOKIE") == "1"


def sign_in(request: Request, response: Response, result: tuple[str, dict]) -> dict:
    token, state = result
    lifetime = DEVICE_SESSION_SECONDS if state["role"] == "device" else ACCOUNT_SESSION_SECONDS
    response.set_cookie(COOKIE_NAME, token, max_age=lifetime, secure=secure_cookie(request), httponly=True,
                        samesite="strict", path="/")
    return state


async def read_photo(request: Request) -> bytes:
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type not in {"image/jpeg", "image/png", "image/webp", "application/octet-stream"}:
        raise HTTPException(415, "Choose a JPEG, PNG, or WebP photo.")
    raw = bytearray()
    try:
        async with asyncio.timeout(30):
            async for chunk in request.stream():
                if len(raw) + len(chunk) > MAX_PHOTO_BYTES:
                    raise HTTPException(413, "Choose a photo no larger than 5 MB.")
                raw.extend(chunk)
    except (ClientDisconnect, TimeoutError):
        raise HTTPException(408, "The upload ended. Please try again.") from None
    return bytes(raw)


def normalize_photo(raw: bytes) -> bytes:
    if not PHOTO_WORKERS.acquire(blocking=False):
        raise HTTPException(503, "Photo processing is busy. Please try again in a moment.")
    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > MAX_PHOTO_PIXELS:
                raise HTTPException(413, "Choose a photo no larger than 24 megapixels.")
            if getattr(source, "is_animated", False):
                raise HTTPException(422, "Choose a single, still photo.")
            source.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
            with (
                ImageOps.exif_transpose(source) as oriented,
                oriented.convert("RGB") as pixels,
                Image.new("RGB", pixels.size) as clean,
            ):
                clean.paste(pixels)
                cropped = BytesIO()
                clean.save(cropped, format="JPEG", quality=85)
                return cropped.getvalue()
    except Image.DecompressionBombError:
        raise HTTPException(413, "Choose a photo no larger than 24 megapixels.") from None
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        raise HTTPException(422, "That photo couldn’t be read. Choose a JPEG, PNG, or WebP photo.") from None
    finally:
        PHOTO_WORKERS.release()


def create_household_router(store: HouseholdStore) -> APIRouter:
    router = APIRouter(prefix="/api/household", tags=["Households"], route_class=HouseholdRoute)

    @router.post("/register", status_code=201)
    def register(request: Request, response: Response, body: Registration) -> dict:
        return sign_in(request, response, store.register(request, body.model_dump()))

    @router.post("/login")
    def login(request: Request, response: Response, body: Credentials) -> dict:
        return sign_in(request, response, store.login(request, body.email, body.password))

    @router.post("/logout", status_code=204)
    def logout(request: Request) -> Response:
        with store.transaction(write=True) as db:
            store.forget_credential(db, request)
        response = Response(status_code=204)
        response.delete_cookie(COOKIE_NAME, path="/", secure=secure_cookie(request), httponly=True, samesite="strict")
        return response

    @router.get("/state")
    def state(request: Request) -> dict:
        with store.transaction() as db:
            return store.state(db, store.authorize(db, request))

    @router.patch("/profile")
    def update_profile(request: Request, body: ProfileUpdate) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            changes = {name: value for name, value in (
                ("preferred_name", body.preferred_name), ("timezone", body.timezone),
                ("form_of_address", body.form_of_address),
            ) if value is not None}
            if changes:
                db.households.update_one({"id": identity.household_id}, {"$set": changes})
            return store.state(db, identity)

    @router.put("/consent")
    def update_consent(request: Request, body: ConsentUpdate) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, "owner")
            if store.sharing_enabled(db, identity.household_id) != body.consent:
                store.record_consent(db, identity.household_id, identity.account_id, body.consent)
            return store.state(db, identity)

    @router.post("/family", status_code=201)
    def add_family(request: Request, body: NewFamilyEntry) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            count = db.family_entries.count_documents({"household_id": identity.household_id})
            require_available(count, MAX_FAMILY_ENTRIES, "Remove a family entry before adding another.")
            entry_id = uuid4().hex
            db.family_entries.insert_one({
                "id": entry_id, "household_id": identity.household_id, "name": body.name,
                "relationship": body.relationship, "caption": body.caption, "photo": None, "photo_version": None,
            })
            return store.family_entry(db, identity.household_id, entry_id)

    @router.patch("/family/{entry_id}")
    def update_family(request: Request, entry_id: str, body: FamilyUpdate) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            changes = {name: value for name, value in (
                ("name", body.name), ("relationship", body.relationship), ("caption", body.caption),
            ) if value is not None}
            if changes:
                db.family_entries.update_one({"id": entry_id, "household_id": identity.household_id}, {"$set": changes})
            return store.family_entry(db, identity.household_id, entry_id)

    @router.delete("/family/{entry_id}", status_code=204)
    def delete_family(request: Request, entry_id: str) -> Response:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            deleted = db.family_entries.delete_one({"id": entry_id, "household_id": identity.household_id})
            if not deleted.deleted_count:
                raise HTTPException(404, "That family entry isn’t available.")
        return Response(status_code=204)

    @router.put("/family/{entry_id}/photo")
    async def upload_photo(request: Request, entry_id: str) -> dict:
        def authorize_upload() -> None:
            with store.transaction() as db:
                identity = store.authorize(db, request, *EDIT_ROLES)
                store.family_entry(db, identity.household_id, entry_id)

        def save_photo(photo: bytes) -> dict:
            with store.transaction(write=True) as db:
                identity = store.authorize(db, request, *EDIT_ROLES)
                db.family_entries.update_one(
                    {"id": entry_id, "household_id": identity.household_id},
                    {"$set": {"photo": Binary(photo), "photo_version": uuid4().hex}},
                )
                return store.family_entry(db, identity.household_id, entry_id)

        await run_in_threadpool(authorize_upload)
        raw = await read_photo(request)
        normalized = await run_in_threadpool(normalize_photo, raw)
        return await run_in_threadpool(save_photo, normalized)

    @router.get("/family/{entry_id}/photo")
    def view_photo(request: Request, entry_id: str) -> Response:
        unavailable = HTTPException(404, "That photo isn’t available.")
        with store.transaction() as db:
            identity = store.authorize(db, request)
            if identity.role == "device" and not store.sharing_enabled(db, identity.household_id):
                raise unavailable
            row = db.family_entries.find_one({"id": entry_id, "household_id": identity.household_id}, ["photo"])
            if row is None or row.get("photo") is None:
                raise unavailable
            return Response(bytes(row["photo"]), media_type="image/jpeg", headers={"Cross-Origin-Resource-Policy": "same-origin"})

    @router.delete("/family/{entry_id}/photo", status_code=204)
    def remove_photo(request: Request, entry_id: str) -> Response:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            updated = db.family_entries.update_one(
                {"id": entry_id, "household_id": identity.household_id},
                {"$set": {"photo": None, "photo_version": None}},
            )
            if not updated.matched_count:
                raise HTTPException(404, "That photo isn’t available.")
        return Response(status_code=204)

    @router.post("/devices/pairing", status_code=201)
    def start_pairing(request: Request, body: PairingRequest) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            grant = store.create_code(db, identity, "pairing", body.label)
            return {"code": grant["code"], "expires_at": grant["expires_at"]}

    @router.post("/devices/redeem")
    def redeem_pairing(request: Request, response: Response, body: CodeRequest) -> dict:
        return sign_in(request, response, store.redeem_device(request, body.code))

    @router.post("/devices/redeem-mobile")
    def redeem_mobile(request: Request, body: CodeRequest) -> dict:
        token, state = store.redeem_device(request, body.code, mobile=True)
        return {"access_token": token, "household": state}

    @router.delete("/devices/{device_id}", status_code=204)
    def revoke_device(request: Request, device_id: str) -> Response:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            deleted = db.devices.delete_one({"id": device_id, "household_id": identity.household_id})
            if not deleted.deleted_count:
                raise HTTPException(404, "That device isn’t available.")
        return Response(status_code=204)

    @router.post("/invitations", status_code=201)
    def create_invitation(request: Request) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, "owner")
            return store.create_code(db, identity, "invitation")

    @router.post("/invitations/redeem")
    def redeem_invitation(request: Request, response: Response, body: AccountCodeRequest) -> dict:
        return sign_in(request, response, store.redeem_invitation(request, body.code, body.email, body.password))

    @router.delete("/invitations/{invitation_id}", status_code=204)
    def revoke_invitation(request: Request, invitation_id: str) -> Response:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, "owner")
            deleted = db.codes.delete_one(
                {"id": invitation_id, "household_id": identity.household_id, "kind": "invitation"},
            )
            if not deleted.deleted_count:
                raise HTTPException(404, "That invitation isn’t available.")
        return Response(status_code=204)

    @router.delete("/caregivers/{account_id}", status_code=204)
    def revoke_caregiver(request: Request, account_id: str) -> Response:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, "owner")
            updated = db.memberships.update_one(
                {"account_id": account_id, "household_id": identity.household_id, "role": "caregiver",
                 "revoked_at": None},
                {"$set": {"revoked_at": now()}},
            )
            if not updated.matched_count:
                raise HTTPException(404, "That caregiver isn’t available.")
            db.account_sessions.delete_many({"account_id": account_id})
            db.accounts.update_one({"id": account_id}, {"$set": {"recovery_hash": None, "recovery_expires_at": None}})
            db.codes.delete_many({"household_id": identity.household_id, "issued_by": account_id})
            db.devices.delete_many({"household_id": identity.household_id, "issued_by": account_id})
        return Response(status_code=204)

    @router.post("/recovery/code", status_code=201)
    def create_recovery_code(request: Request) -> dict:
        with store.transaction(write=True) as db:
            identity = store.authorize(db, request, *EDIT_ROLES)
            return store.create_recovery_code(db, identity.account_id)

    @router.post("/recovery/reset")
    def reset_account(request: Request, response: Response, body: AccountCodeRequest) -> dict:
        return sign_in(request, response, store.recover_account(request, body.code, body.email, body.password))

    return router
