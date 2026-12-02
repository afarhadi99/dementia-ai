"""MongoDB collections and scoped transactions for households and their credentials."""

import hashlib
import os
import re
import secrets
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from functools import partial
from threading import BoundedSemaphore, Lock
from typing import Any, Literal
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument, timeout
from pymongo.client_session import ClientSession
from pymongo.collection import Collection
from pymongo.database import Database
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

COOKIE_NAME = "companion_identity"
ACCOUNT_SESSION_SECONDS = 12 * 60 * 60
DEVICE_SESSION_SECONDS = 30 * 24 * 60 * 60
PAIRING_SECONDS = 10 * 60
INVITATION_SECONDS = 24 * 60 * 60
RECOVERY_SECONDS = 365 * 24 * 60 * 60
MAX_FAMILY_ENTRIES = 50
MAX_DEVICES = 10
MAX_INVITATIONS = 10
MAX_CAREGIVERS = 10
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}")
PASSWORD_HASHER = PasswordHasher(time_cost=2, memory_cost=32 * 1024, parallelism=1)
PASSWORD_WORKERS = BoundedSemaphore(4)
DUMMY_PASSWORD_HASH = "$argon2id$v=19$m=32768,t=2,p=1$ZHVtbXktYWNjb3VudC1zYWx0$fltaAvGQ1ODyEh/vWRur+1bnqVcjRv4ctpqgWm3fY24"
SCHEMA_VERSION = 1
DEFAULT_MONGODB_URI = "mongodb://127.0.0.1:27017/?directConnection=true"
DEFAULT_DATABASE = "daylily"

Document = dict[str, Any]
IndexSpec = tuple[str, list[tuple[str, int]], dict]

# Unique indexes stand in for the former relational keys. Nullable unique values use partial
# indexes so that documents without a value never collide.
INDEXES: list[IndexSpec] = [
    ("accounts", [("id", ASCENDING)], {"unique": True}),
    ("accounts", [("email", ASCENDING)], {"unique": True}),
    ("households", [("id", ASCENDING)], {"unique": True}),
    ("memberships", [("account_id", ASCENDING)], {"unique": True}),
    ("memberships", [("household_id", ASCENDING)], {}),
    ("consents", [("id", ASCENDING)], {"unique": True}),
    ("consents", [("household_id", ASCENDING), ("id", DESCENDING)], {}),
    ("family_entries", [("id", ASCENDING)], {"unique": True}),
    ("family_entries", [("household_id", ASCENDING)], {}),
    ("account_sessions", [("token_hash", ASCENDING)], {"unique": True}),
    ("account_sessions", [("account_id", ASCENDING)], {}),
    ("devices", [("id", ASCENDING)], {"unique": True}),
    ("devices", [("token_hash", ASCENDING)], {"unique": True}),
    ("devices", [("household_id", ASCENDING)], {}),
    ("codes", [("id", ASCENDING)], {"unique": True}),
    ("codes", [("code_hash", ASCENDING)], {"unique": True}),
    ("codes", [("household_id", ASCENDING), ("kind", ASCENDING)], {}),
    ("memory_settings", [("household_id", ASCENDING)], {"unique": True}),
    ("personal_memories", [("id", ASCENDING)], {"unique": True}),
    ("personal_memories", [("household_id", ASCENDING), ("topic", ASCENDING)], {"unique": True}),
    ("memory_search_documents", [("household_id", ASCENDING), ("note_id", ASCENDING)], {"unique": True}),
    ("medication_schedules", [("id", ASCENDING)], {"unique": True}),
    ("medication_schedules", [("household_id", ASCENDING)], {}),
    ("medication_schedule_versions", [("schedule_id", ASCENDING), ("version", ASCENDING)], {"unique": True}),
    ("medication_revision_checkpoints", [("schedule_id", ASCENDING), ("schedule_version", ASCENDING)],
     {"unique": True}),
    ("medication_occurrences", [("id", ASCENDING)], {"unique": True}),
    ("medication_occurrences", [("schedule_id", ASCENDING), ("local_date", ASCENDING), ("local_time", ASCENDING)],
     {"unique": True}),
    ("medication_occurrences", [("schedule_id", ASCENDING), ("status", ASCENDING), ("due_at", ASCENDING)], {}),
    ("medication_occurrence_events", [("occurrence_id", ASCENDING), ("_id", ASCENDING)], {}),
    ("trusted_contacts", [("id", ASCENDING)], {"unique": True}),
    ("trusted_contacts", [("household_id", ASCENDING)], {}),
    ("phone_accounts", [("household_id", ASCENDING)], {"unique": True}),
    ("phone_accounts", [("number", ASCENDING)],
     {"unique": True, "partialFilterExpression": {"number": {"$type": "string"}}}),
]


def _hide_id(projection):
    if projection is None:
        return {"_id": 0}
    if isinstance(projection, dict):
        return projection if "_id" in projection else {**projection, "_id": 0}
    return {**{name: 1 for name in projection}, "_id": 0}


class SessionCollection:
    """A collection bound to one transaction. Reads return plain documents without ``_id``."""

    def __init__(self, collection: Collection, session: ClientSession):
        self._collection = collection
        self._session = session

    def __getattr__(self, name: str):
        return partial(getattr(self._collection, name), session=self._session)

    def find(self, filter: Document | None = None, projection=None, **options):
        return self._collection.find(filter or {}, _hide_id(projection), session=self._session, **options)

    def find_one(self, filter: Document | None = None, projection=None, **options) -> Document | None:
        return self._collection.find_one(filter or {}, _hide_id(projection), session=self._session, **options)


class Transaction:
    """Attribute access returns a collection bound to the active MongoDB transaction."""

    def __init__(self, database: Database, session: ClientSession):
        self._database = database
        self._session = session

    def __getattr__(self, name: str) -> SessionCollection:
        if name.startswith("_"):
            raise AttributeError(name)
        return SessionCollection(self._database[name], self._session)

    def next_sequence(self, name: str) -> int:
        counter = self._database["counters"].find_one_and_update(
            {"_id": name}, {"$inc": {"value": 1}}, upsert=True, return_document=ReturnDocument.AFTER,
            session=self._session,
        )
        return counter["value"]


@dataclass(frozen=True)
class HouseholdIdentity:
    household_id: str
    role: Literal["owner", "caregiver", "device", "phone"]
    token_hash: str = field(repr=False)
    account_id: str | None = None

    def can_use_memory(self, setup_mode: str) -> bool:
        return self.role in {"device", "phone"} or (self.role == "owner" and setup_mode == "self")


def default_mongodb_uri() -> str:
    return os.getenv("MONGODB_URI", "").strip() or DEFAULT_MONGODB_URI


def default_database_name() -> str:
    return os.getenv("MONGODB_DATABASE", "").strip() or DEFAULT_DATABASE


_CLIENTS: dict[str, MongoClient] = {}
_CLIENTS_LOCK = Lock()
_WRITE_LOCKS: dict[tuple[str, str], Lock] = {}


def mongo_client(uri: str) -> MongoClient:
    with _CLIENTS_LOCK:
        client = _CLIENTS.get(uri)
        if client is None:
            client = _CLIENTS[uri] = MongoClient(uri, serverSelectionTimeoutMS=10_000)
        return client


def write_lock(uri: str, database: str) -> Lock:
    with _CLIENTS_LOCK:
        return _WRITE_LOCKS.setdefault((uri, database), Lock())


def token_hash(token: str | None) -> str | None:
    if not token or not TOKEN_PATTERN.fullmatch(token):
        return None
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def now() -> int:
    return int(time.time())


def code_hash(code: str, kind: str, length: int) -> str | None:
    normalized = re.sub(r"[\s-]+", "", code).upper()
    if len(normalized) != length or any(character not in CODE_ALPHABET for character in normalized):
        return None
    return hashlib.sha256(f"{kind}:{normalized}".encode("ascii")).hexdigest()


def new_code(length: int) -> str:
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(length))
    return "-".join(code[index:index + 4] for index in range(0, length, 4))


def password_work(password: str, encoded: str | None = None) -> str | bool:
    if not PASSWORD_WORKERS.acquire(blocking=False):
        raise HTTPException(503, "Sign-in is busy. Please try again in a moment.")
    try:
        if encoded is None:
            return PASSWORD_HASHER.hash(password)
        try:
            return PASSWORD_HASHER.verify(encoded, password)
        except VerificationError:
            return False
    finally:
        PASSWORD_WORKERS.release()


def require_available(count: int, limit: int, detail: str) -> None:
    if count >= limit:
        raise HTTPException(409, detail)


class HouseholdStore:
    """Household data in MongoDB.

    Writers in one gateway process are serialized, as the previous SQLite store did with
    ``BEGIN IMMEDIATE``, and every block runs in a multi-document transaction. The database must
    therefore be a replica set: MongoDB Atlas, or a local single-node replica set. Run one gateway
    process per database.
    """

    def __init__(self, uri: str | None = None, database: str | None = None):
        self.uri = uri or default_mongodb_uri()
        self.database_name = database or default_database_name()
        self._client = mongo_client(self.uri)
        self._database = self._client[self.database_name]
        self._write_lock = write_lock(self.uri, self.database_name)
        self._initialization_lock = Lock()
        self._initialized = False

    def initialize(self) -> None:
        from .phone_dispatch import PHONE_DISPATCH_INDEXES
        from .phone_voice import PHONE_VOICE_INDEXES

        with self._initialization_lock:
            if self._initialized:
                return
            meta = self._database["meta"].find_one({"_id": "schema"})
            if meta and meta["version"] > SCHEMA_VERSION:
                raise RuntimeError("This household database requires a newer gateway.")
            # Collections are created up front because DDL cannot run inside the transactions below.
            existing = set(self._database.list_collection_names())
            for name, keys, options in INDEXES + PHONE_DISPATCH_INDEXES + PHONE_VOICE_INDEXES:
                if name not in existing:
                    self._database.create_collection(name)
                    existing.add(name)
                self._database[name].create_index(keys, **options)
            for name in ("counters", "phone_pin_failures"):
                if name not in existing:
                    self._database.create_collection(name)
            self._database["meta"].update_one({"_id": "schema"}, {"$set": {"version": SCHEMA_VERSION}}, upsert=True)
            self._initialized = True

    def drop(self) -> None:
        """Delete the whole database. Intended for disposable test databases."""
        self._client.drop_database(self.database_name)
        self._initialized = False

    def check_ready(self) -> None:
        """Check database access and transaction support without changing any data."""
        with timeout(3), self._client.start_session() as session, session.start_transaction(
            read_concern=ReadConcern("snapshot"),
        ):
            self._database["meta"].find_one({"_id": "schema"}, {"_id": 1}, session=session)

    def search_memory(self, pipeline: list[dict]) -> list[Document]:
        # Vector Search runs outside MongoDB's transactional snapshot.
        return list(self._database["memory_search_documents"].aggregate(pipeline))

    def memory_search_index(self, name: str, model=None) -> str:
        with timeout(4):
            collection = self._database["memory_search_documents"]
            indexes = list(collection.list_search_indexes(name=name))
            if indexes:
                expected = model.document["definition"] if model else None
                actual = indexes[0].get("latestDefinition")
                if expected and actual and not all(
                    any(all(field.get(key) == value for key, value in wanted.items())
                        for field in actual.get("fields", []))
                    for wanted in expected["fields"]
                ):
                    return "incompatible"
                if indexes[0].get("queryable"):
                    return "ready"
                provider_status = indexes[0].get("status")
                if provider_status in {"FAILED", "STALE", "UNKNOWN", "DOES_NOT_EXIST"}:
                    return provider_status.lower()
                return "building"
            if model:
                collection.create_search_index(model)
                return "building"
            return "missing"

    @contextmanager
    def transaction(self, *, write: bool = False):
        self.initialize()
        with (
            self._write_lock if write else nullcontext(),
            self._client.start_session() as session,
            session.start_transaction(
                read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority"),
            ),
        ):
            yield Transaction(self._database, session)

    @staticmethod
    def _identity(db: Transaction, digest: str | None) -> HouseholdIdentity | None:
        if digest is None:
            return None
        session = db.account_sessions.find_one({"token_hash": digest, "expires_at": {"$gt": now()}}, ["account_id"])
        if session:
            membership = db.memberships.find_one({"account_id": session["account_id"], "revoked_at": None})
            if membership:
                return HouseholdIdentity(membership["household_id"], membership["role"], digest,
                                         membership["account_id"])
        device = db.devices.find_one(
            {"token_hash": digest, "expires_at": {"$gt": now()}, "transport": {"$ne": "mobile"}}, ["household_id"],
        )
        return HouseholdIdentity(device["household_id"], "device", digest) if device else None

    @staticmethod
    def mobile_digest(request: Request) -> str | None:
        scheme, _, value = request.headers.get("authorization", "").partition(" ")
        return token_hash(value) if scheme.lower() == "bearer" else None

    def request_identity(self, db: Transaction, request: Request) -> HouseholdIdentity | None:
        if "authorization" not in request.headers:
            return self._identity(db, token_hash(request.cookies.get(COOKIE_NAME)))
        digest = self.mobile_digest(request)
        if digest is None:
            return None
        device = db.devices.find_one(
            {"token_hash": digest, "expires_at": {"$gt": now()}, "transport": "mobile"}, ["household_id"],
        )
        return HouseholdIdentity(device["household_id"], "device", digest) if device else None

    def resolve_request(self, request: Request) -> HouseholdIdentity | None:
        if not (request.cookies.get(COOKIE_NAME) or self.mobile_digest(request)):
            return None
        with self.transaction() as db:
            return self.request_identity(db, request)

    def authorize(self, db: Transaction, request: Request, *roles: str) -> HouseholdIdentity:
        identity = self.request_identity(db, request)
        if identity is None:
            raise HTTPException(401, "Please sign in or pair this device.")
        if roles and identity.role not in roles:
            raise HTTPException(403, "This account cannot make that change.")
        return identity

    @staticmethod
    def latest_consent(db: Transaction, household_id: str) -> Document | None:
        return db.consents.find_one({"household_id": household_id}, ["id", "enabled"], sort=[("id", DESCENDING)])

    def sharing_enabled(self, db: Transaction, household_id: str) -> bool:
        consent = self.latest_consent(db, household_id)
        return bool(consent and consent["enabled"])

    def conversation_profile(self, identity: HouseholdIdentity) -> dict | None:
        with self.transaction() as db:
            if identity.role == "device":
                device = db.devices.find_one({"token_hash": identity.token_hash, "expires_at": {"$gt": now()}},
                                             ["household_id"])
                current = HouseholdIdentity(device["household_id"], "device", identity.token_hash) if device else None
            else:
                current = self._identity(db, identity.token_hash)
            if current != identity:
                return None
            return self.shared_conversation_record(db, identity.household_id)

    def shared_conversation_record(self, db: Transaction, household_id: str) -> dict | None:
        """Read permitted facts only after the caller has authenticated the participant."""
        consent = self.latest_consent(db, household_id)
        if consent is None or not consent["enabled"]:
            return None
        profile = db.households.find_one({"id": household_id}, ["preferred_name", "form_of_address"])
        family = db.family_entries.find(
            {"household_id": household_id}, ["name", "relationship", "caption"], sort=[("_id", ASCENDING)],
        )
        # Names and relationships only: the conversation never needs, speaks or stores the numbers.
        contacts = db.trusted_contacts.find(
            {"household_id": household_id}, ["name", "relationship"], sort=[("_id", ASCENDING)],
        )
        return {**profile, "sharing_revision": consent["id"], "family": list(family), "contacts": list(contacts)}

    @staticmethod
    def _family_value(row: Document) -> dict:
        entry_id = row["id"]
        version = row.get("photo_version")
        photo_url = f"/api/household/family/{entry_id}/photo?v={version}" if version else None
        return {
            "id": entry_id,
            "name": row["name"],
            "relationship": row["relationship"],
            "caption": row["caption"],
            "photo_url": photo_url,
        }

    def state(self, db: Transaction, identity: HouseholdIdentity) -> dict:
        household_id = identity.household_id
        is_device = identity.role == "device"
        consent = self.sharing_enabled(db, household_id)
        result = {"role": identity.role, "household_id": household_id, "consent": consent,
                  "family": [], "contacts": [], "devices": [], "caregivers": [], "invitations": []}
        if is_device and not consent:
            result["profile"] = {"preferred_name": "Companion", "timezone": "UTC",
                                 "form_of_address": "Companion", "setup_mode": "self"}
            return result

        result["profile"] = db.households.find_one(
            {"id": household_id}, ["preferred_name", "timezone", "form_of_address", "setup_mode"],
        )
        if consent and identity.can_use_memory(result["profile"]["setup_mode"]):
            setting = db.memory_settings.find_one({"household_id": household_id}, ["enabled", "revision"])
            result["memory"] = {"enabled": bool(setting and setting["enabled"]),
                                "revision": setting["revision"] if setting else 0}
        result["family"] = [self._family_value(row) for row in db.family_entries.find(
            {"household_id": household_id}, ["id", "name", "relationship", "caption", "photo_version"],
            sort=[("_id", ASCENDING)],
        )]
        # Shared with paired devices only while profile sharing is on (checked above), so the
        # companion can offer a "call someone" action.
        result["contacts"] = list(db.trusted_contacts.find(
            {"household_id": household_id}, ["id", "name", "relationship", "phone"], sort=[("_id", ASCENDING)],
        ))
        if not is_device:
            result["devices"] = list(db.devices.find(
                {"household_id": household_id, "expires_at": {"$gt": now()}}, ["id", "label", "created_at"],
                sort=[("created_at", ASCENDING), ("_id", ASCENDING)],
            ))
        if identity.role == "owner":
            caregiver_ids = [row["account_id"] for row in db.memberships.find(
                {"household_id": household_id, "role": "caregiver", "revoked_at": None}, ["account_id"],
            )]
            result["caregivers"] = list(db.accounts.find(
                {"id": {"$in": caregiver_ids}}, ["id", "email"], sort=[("email", ASCENDING)],
            ))
            result["invitations"] = list(db.codes.find(
                {"household_id": household_id, "kind": "invitation", "expires_at": {"$gt": now()}},
                ["id", "expires_at"], sort=[("expires_at", ASCENDING), ("_id", ASCENDING)],
            ))
        return result

    @staticmethod
    def forget_credential(db: Transaction, request: Request) -> None:
        if "authorization" in request.headers:
            digest = HouseholdStore.mobile_digest(request)
            if digest:
                db.devices.delete_one({"token_hash": digest, "transport": "mobile"})
            return
        digest = token_hash(request.cookies.get(COOKIE_NAME))
        if digest:
            db.account_sessions.delete_many({"token_hash": digest})
            db.devices.delete_many({"token_hash": digest, "transport": {"$ne": "mobile"}})

    def issue_account_session(self, db: Transaction, request: Request, account_id: str) -> tuple[str, dict]:
        self.forget_credential(db, request)
        db.account_sessions.delete_many({"expires_at": {"$lte": now()}})
        token = secrets.token_urlsafe(32)
        digest = token_hash(token)
        db.account_sessions.insert_one(
            {"token_hash": digest, "account_id": account_id, "expires_at": now() + ACCOUNT_SESSION_SECONDS},
        )
        identity = self._identity(db, digest)
        if identity is None:
            raise HTTPException(401, "This account doesn’t have an active household.")
        return token, self.state(db, identity)

    @staticmethod
    def _new_account(db: Transaction, account_id: str, email: str, password_hash: str) -> None:
        db.accounts.insert_one({"id": account_id, "email": email, "password_hash": password_hash,
                                "recovery_hash": None, "recovery_expires_at": None})

    def register(self, request: Request, values: dict) -> tuple[str, dict]:
        encoded = password_work(values["password"])
        with self.transaction(write=True) as db:
            if db.accounts.find_one({"email": values["email"]}, ["id"]):
                raise HTTPException(409, "Please sign in or choose a different account email.")
            account_id, household_id = uuid4().hex, uuid4().hex
            self._new_account(db, account_id, values["email"], encoded)
            db.households.insert_one({
                "id": household_id, "preferred_name": values["preferred_name"], "timezone": values["timezone"],
                "form_of_address": values["form_of_address"] or values["preferred_name"],
                "setup_mode": values["setup_mode"],
            })
            db.memberships.insert_one(
                {"account_id": account_id, "household_id": household_id, "role": "owner", "revoked_at": None},
            )
            self.record_consent(db, household_id, account_id, values["consent"])
            return self.issue_account_session(db, request, account_id)

    def login(self, request: Request, email: str, password: str) -> tuple[str, dict]:
        with self.transaction() as db:
            account = db.accounts.find_one({"email": email}, ["id", "password_hash"])
        recorded_hash = account["password_hash"] if account else DUMMY_PASSWORD_HASH
        verified = password_work(password, recorded_hash)
        unavailable = HTTPException(401, "That email or password didn’t work.")
        if account is None or not verified:
            raise unavailable
        refreshed = password_work(password) if PASSWORD_HASHER.check_needs_rehash(recorded_hash) else recorded_hash
        with self.transaction(write=True) as db:
            updated = db.accounts.update_one(
                {"id": account["id"], "password_hash": recorded_hash}, {"$set": {"password_hash": refreshed}},
            )
            if not updated.matched_count:
                raise unavailable
            return self.issue_account_session(db, request, account["id"])

    @staticmethod
    def record_consent(db: Transaction, household_id: str, account_id: str, enabled: bool) -> None:
        db.consents.insert_one({
            "id": db.next_sequence("consents"), "household_id": household_id, "enabled": bool(enabled),
            "recorded_by": account_id, "recorded_at": now(),
        })
        if not enabled:
            db.memory_search_documents.delete_many({"household_id": household_id})

    def family_entry(self, db: Transaction, household_id: str, entry_id: str) -> dict:
        row = db.family_entries.find_one(
            {"id": entry_id, "household_id": household_id},
            ["id", "name", "relationship", "caption", "photo_version"],
        )
        if row is None:
            raise HTTPException(404, "That family entry isn’t available.")
        return self._family_value(row)

    def create_code(self, db: Transaction, identity: HouseholdIdentity, kind: str, label: str | None = None) -> dict:
        household_id = identity.household_id
        db.codes.delete_many({"expires_at": {"$lte": now()}})
        if kind == "pairing":
            db.codes.delete_many({"household_id": household_id, "kind": "pairing"})
        else:
            count = db.codes.count_documents({"household_id": household_id, "kind": "invitation"})
            require_available(count, MAX_INVITATIONS, "Revoke an existing invitation before creating another.")
        lifetime = PAIRING_SECONDS if kind == "pairing" else INVITATION_SECONDS
        code, code_id, expires_at = new_code(12), uuid4().hex, now() + lifetime
        db.codes.insert_one({
            "id": code_id, "household_id": household_id, "code_hash": code_hash(code, kind, 12), "kind": kind,
            "issued_by": identity.account_id, "label": label, "expires_at": expires_at,
        })
        return {"id": code_id, "code": code, "expires_at": expires_at}

    @staticmethod
    def find_code(db: Transaction, code: str, kind: str) -> Document:
        digest = code_hash(code, kind, 12)
        row = None if digest is None else db.codes.find_one(
            {"code_hash": digest, "kind": kind, "expires_at": {"$gt": now()}},
            ["id", "household_id", "label", "issued_by"],
        )
        if row is None:
            raise HTTPException(422, "That code is invalid, expired, or already used.")
        return row

    def redeem_device(self, request: Request, code: str, *, mobile: bool = False) -> tuple[str, dict]:
        with self.transaction(write=True) as db:
            grant = self.find_code(db, code, "pairing")
            db.devices.delete_many({"expires_at": {"$lte": now()}})
            count = db.devices.count_documents({"household_id": grant["household_id"]})
            require_available(count, MAX_DEVICES, "Revoke a device before pairing another.")
            if not mobile:
                self.forget_credential(db, request)
            token = secrets.token_urlsafe(32)
            digest = token_hash(token)
            db.devices.insert_one({
                "id": uuid4().hex, "household_id": grant["household_id"], "label": grant["label"],
                "token_hash": digest, "issued_by": grant["issued_by"], "created_at": now(),
                "expires_at": now() + DEVICE_SESSION_SECONDS,
                "transport": "mobile" if mobile else "browser",
            })
            db.codes.delete_one({"id": grant["id"]})
            identity = HouseholdIdentity(grant["household_id"], "device", digest)
            return token, self.state(db, identity)

    def redeem_invitation(self, request: Request, code: str, email: str, password: str) -> tuple[str, dict]:
        with self.transaction() as db:
            self.find_code(db, code, "invitation")
            account = db.accounts.find_one({"email": email}, ["id", "password_hash"])
        if account:
            if not password_work(password, account["password_hash"]):
                raise HTTPException(401, "That email or password didn’t work.")
        else:
            encoded = password_work(password)

        with self.transaction(write=True) as db:
            grant = self.find_code(db, code, "invitation")
            household_id = grant["household_id"]
            count = db.memberships.count_documents(
                {"household_id": household_id, "role": "caregiver", "revoked_at": None},
            )
            require_available(count, MAX_CAREGIVERS, "This household already has the maximum number of caregivers.")
            current_account = db.accounts.find_one({"email": email}, ["id", "password_hash"])
            if current_account != account:
                raise HTTPException(409, "The account changed. Please try again.")
            if account:
                account_id = account["id"]
                revived = db.memberships.update_one(
                    {"account_id": account_id, "household_id": household_id, "role": "caregiver",
                     "revoked_at": {"$ne": None}},
                    {"$set": {"revoked_at": None}},
                )
                if not revived.matched_count:
                    raise HTTPException(409, "This email already belongs to a household account.")
            else:
                account_id = uuid4().hex
                self._new_account(db, account_id, email, encoded)
                db.memberships.insert_one(
                    {"account_id": account_id, "household_id": household_id, "role": "caregiver",
                     "revoked_at": None},
                )
            db.codes.delete_one({"id": grant["id"]})
            return self.issue_account_session(db, request, account_id)

    def create_recovery_code(self, db: Transaction, account_id: str) -> dict:
        code = new_code(24)
        expires_at = now() + RECOVERY_SECONDS
        db.accounts.update_one(
            {"id": account_id},
            {"$set": {"recovery_hash": code_hash(code, "recovery", 24), "recovery_expires_at": expires_at}},
        )
        return {"code": code, "expires_at": expires_at}

    @staticmethod
    def _recoverable_account(db: Transaction, email: str, digest: str | None) -> Document | None:
        if digest is None:
            return None
        account = db.accounts.find_one(
            {"email": email, "recovery_hash": digest, "recovery_expires_at": {"$gt": now()}}, ["id"],
        )
        if account is None or db.memberships.find_one({"account_id": account["id"], "revoked_at": None}) is None:
            return None
        return account

    def recover_account(self, request: Request, code: str, email: str, password: str) -> tuple[str, dict]:
        digest = code_hash(code, "recovery", 24)
        invalid = HTTPException(422, "That recovery code is invalid, expired, or already used.")
        with self.transaction() as db:
            if self._recoverable_account(db, email, digest) is None:
                raise invalid
        encoded = password_work(password)
        with self.transaction(write=True) as db:
            account = self._recoverable_account(db, email, digest)
            if account is None:
                raise invalid
            db.accounts.update_one(
                {"id": account["id"]},
                {"$set": {"password_hash": encoded, "recovery_hash": None, "recovery_expires_at": None}},
            )
            db.account_sessions.delete_many({"account_id": account["id"]})
            return self.issue_account_session(db, request, account["id"])
