"""SQLite schema and scoped transactions for households and their credentials."""

import hashlib
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from threading import BoundedSemaphore, Lock
from typing import Literal
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request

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
SCHEMA_VERSION = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    recovery_hash TEXT,
    recovery_expires_at INTEGER
);
CREATE TABLE IF NOT EXISTS households (
    id TEXT PRIMARY KEY,
    preferred_name TEXT NOT NULL,
    timezone TEXT NOT NULL,
    form_of_address TEXT NOT NULL,
    setup_mode TEXT NOT NULL CHECK (setup_mode IN ('self', 'assisted'))
);
CREATE TABLE IF NOT EXISTS memberships (
    account_id TEXT PRIMARY KEY REFERENCES accounts(id),
    household_id TEXT NOT NULL REFERENCES households(id),
    role TEXT NOT NULL CHECK (role IN ('owner', 'caregiver')),
    revoked_at INTEGER
);
CREATE INDEX IF NOT EXISTS memberships_household ON memberships(household_id);
CREATE TABLE IF NOT EXISTS consents (
    id INTEGER PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id),
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    recorded_by TEXT NOT NULL REFERENCES accounts(id),
    recorded_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS consents_household ON consents(household_id, id);
CREATE TABLE IF NOT EXISTS family_entries (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id),
    name TEXT NOT NULL,
    relationship TEXT NOT NULL,
    caption TEXT NOT NULL,
    photo BLOB,
    photo_version TEXT
);
CREATE INDEX IF NOT EXISTS family_household ON family_entries(household_id);
CREATE TABLE IF NOT EXISTS account_sessions (
    token_hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_account ON account_sessions(account_id);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id),
    label TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    issued_by TEXT NOT NULL REFERENCES accounts(id),
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS devices_household ON devices(household_id);
CREATE TABLE IF NOT EXISTS codes (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id),
    code_hash TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('pairing', 'invitation')),
    issued_by TEXT NOT NULL REFERENCES accounts(id),
    label TEXT,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS codes_household ON codes(household_id, kind);
CREATE TABLE IF NOT EXISTS memory_settings (
    household_id TEXT PRIMARY KEY REFERENCES households(id),
    enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
    revision INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS personal_memories (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id),
    topic TEXT NOT NULL,
    content TEXT NOT NULL,
    source_session TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    UNIQUE(household_id, topic)
);
CREATE TABLE IF NOT EXISTS medication_schedules (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL REFERENCES households(id),
    timezone TEXT NOT NULL,
    current_version INTEGER NOT NULL,
    notice_recorded_at INTEGER NOT NULL,
    notice_recorded_by TEXT NOT NULL REFERENCES accounts(id),
    cancelled_at INTEGER,
    cancelled_by TEXT REFERENCES accounts(id)
);
CREATE INDEX IF NOT EXISTS medication_schedules_household ON medication_schedules(household_id);
CREATE TABLE IF NOT EXISTS medication_schedule_versions (
    schedule_id TEXT NOT NULL REFERENCES medication_schedules(id),
    version INTEGER NOT NULL,
    name TEXT NOT NULL,
    wording TEXT NOT NULL,
    times_json TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT,
    paused INTEGER NOT NULL CHECK (paused IN (0, 1)),
    quiet_start TEXT,
    quiet_end TEXT,
    authored_at INTEGER NOT NULL,
    authored_by TEXT NOT NULL REFERENCES accounts(id),
    PRIMARY KEY (schedule_id, version)
);
CREATE TABLE IF NOT EXISTS medication_revision_checkpoints (
    schedule_id TEXT NOT NULL,
    schedule_version INTEGER NOT NULL,
    closed_through TEXT NOT NULL,
    PRIMARY KEY (schedule_id, schedule_version),
    FOREIGN KEY (schedule_id, schedule_version) REFERENCES medication_schedule_versions(schedule_id, version)
);
CREATE TABLE IF NOT EXISTS medication_occurrences (
    id TEXT PRIMARY KEY,
    schedule_id TEXT NOT NULL,
    schedule_version INTEGER NOT NULL,
    local_date TEXT NOT NULL,
    local_time TEXT NOT NULL,
    due_at INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('delivered', 'acknowledged', 'declined', 'unanswered', 'failed', 'quiet')),
    UNIQUE (schedule_id, local_date, local_time),
    FOREIGN KEY (schedule_id, schedule_version) REFERENCES medication_schedule_versions(schedule_id, version)
);
CREATE INDEX IF NOT EXISTS medication_occurrences_expiry ON medication_occurrences(schedule_id, status, due_at);
CREATE TABLE IF NOT EXISTS medication_occurrence_events (
    id INTEGER PRIMARY KEY,
    occurrence_id TEXT NOT NULL REFERENCES medication_occurrences(id),
    status TEXT NOT NULL,
    recorded_at INTEGER NOT NULL,
    actor_role TEXT NOT NULL CHECK (actor_role IN ('owner', 'device', 'system')),
    actor_id TEXT
);
CREATE INDEX IF NOT EXISTS medication_occurrence_events_order ON medication_occurrence_events(occurrence_id, id);
CREATE TABLE IF NOT EXISTS phone_accounts (
    household_id TEXT PRIMARY KEY REFERENCES households(id),
    number TEXT UNIQUE,
    pin_hash TEXT,
    verified INTEGER NOT NULL DEFAULT 0 CHECK(verified IN (0,1)),
    outbound INTEGER NOT NULL DEFAULT 0 CHECK(outbound IN (0,1)),
    requested_calls INTEGER NOT NULL DEFAULT 0 CHECK(requested_calls IN (0,1)),
    revision INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    quiet_start TEXT NOT NULL,
    quiet_end TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class HouseholdIdentity:
    household_id: str
    role: Literal["owner", "caregiver", "device", "phone"]
    token_hash: str = field(repr=False)
    account_id: str | None = None

    def can_use_memory(self, setup_mode: str) -> bool:
        return self.role in {"device", "phone"} or (self.role == "owner" and setup_mode == "self")


def default_household_path() -> Path:
    configured = os.getenv("HOUSEHOLD_DB_PATH", "").strip()
    if configured:
        return Path(configured).expanduser()
    data_home = os.getenv("LOCALAPPDATA") or os.getenv("XDG_DATA_HOME")
    base = Path(data_home) if data_home else Path.home() / ".local" / "share"
    return base / "daylily" / "households.sqlite3"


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
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else default_household_path()
        self._initialization_lock = Lock()
        self._initialized = False

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA secure_delete=ON")
        return connection

    def initialize(self) -> None:
        with self._initialization_lock:
            if self._initialized:
                return
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
            with closing(self._connect()) as db:
                db.execute("PRAGMA journal_mode=WAL")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version > SCHEMA_VERSION:
                    raise RuntimeError("This household database requires a newer gateway.")
                if version < SCHEMA_VERSION:
                    self._initialize_schema(db)
            self._initialized = True

    @staticmethod
    def _initialize_schema(db: sqlite3.Connection) -> None:
        from .phone_dispatch import PHONE_DISPATCH_SCHEMA, migrate_phone_medication_actor
        from .phone_voice import PHONE_VOICE_SCHEMA

        with db:
            db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + PHONE_DISPATCH_SCHEMA + PHONE_VOICE_SCHEMA)
            migrate_phone_medication_actor(db)
            photo_columns = {row["name"] for row in db.execute("PRAGMA table_info(family_entries)")}
            if "photo_version" not in photo_columns:
                db.execute("ALTER TABLE family_entries ADD COLUMN photo_version TEXT")
                db.execute("UPDATE family_entries SET photo_version = lower(hex(randomblob(12))) WHERE photo IS NOT NULL")

            # Early development databases may be missing the pairing grant issuer.
            for table in ("codes", "devices"):
                columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
                if "issued_by" not in columns:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN issued_by TEXT REFERENCES accounts(id)")
                    db.execute(f"""UPDATE {table} SET issued_by = (
                        SELECT m.account_id FROM memberships m WHERE m.household_id = {table}.household_id AND m.role = 'owner'
                    )""")
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    @contextmanager
    def transaction(self, *, write: bool = False):
        self.initialize()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    @staticmethod
    def _identity(db: sqlite3.Connection, digest: str | None) -> HouseholdIdentity | None:
        if digest is None:
            return None
        row = db.execute(
            """SELECT m.household_id, m.role, m.account_id
               FROM account_sessions s JOIN memberships m ON m.account_id = s.account_id
               WHERE s.token_hash = ? AND s.expires_at > ? AND m.revoked_at IS NULL""",
            (digest, now()),
        ).fetchone()
        if row:
            return HouseholdIdentity(row["household_id"], row["role"], digest, row["account_id"])
        row = db.execute(
            "SELECT household_id FROM devices WHERE token_hash = ? AND expires_at > ?", (digest, now())
        ).fetchone()
        return HouseholdIdentity(row["household_id"], "device", digest) if row else None

    def resolve_request(self, request: Request) -> HouseholdIdentity | None:
        digest = token_hash(request.cookies.get(COOKIE_NAME))
        if digest is None:
            return None
        with self.transaction() as db:
            return self._identity(db, digest)

    def authorize(self, db: sqlite3.Connection, request: Request, *roles: str) -> HouseholdIdentity:
        identity = self._identity(db, token_hash(request.cookies.get(COOKIE_NAME)))
        if identity is None:
            raise HTTPException(401, "Please sign in or pair this device.")
        if roles and identity.role not in roles:
            raise HTTPException(403, "This account cannot make that change.")
        return identity

    @staticmethod
    def latest_consent(db: sqlite3.Connection, household_id: str) -> sqlite3.Row | None:
        return db.execute(
            "SELECT id, enabled FROM consents WHERE household_id = ? ORDER BY id DESC LIMIT 1", (household_id,)
        ).fetchone()

    def sharing_enabled(self, db: sqlite3.Connection, household_id: str) -> bool:
        consent = self.latest_consent(db, household_id)
        return bool(consent and consent["enabled"])

    def conversation_profile(self, identity: HouseholdIdentity) -> dict | None:
        with self.transaction() as db:
            current = self._identity(db, identity.token_hash)
            if current != identity:
                return None
            return self.shared_conversation_record(db, identity.household_id)

    def shared_conversation_record(self, db: sqlite3.Connection, household_id: str) -> dict | None:
        """Read permitted facts only after the caller has authenticated the participant."""
        consent = self.latest_consent(db, household_id)
        if consent is None or not consent["enabled"]:
            return None
        profile = db.execute(
            "SELECT preferred_name, form_of_address FROM households WHERE id = ?", (household_id,)
        ).fetchone()
        family = db.execute(
            "SELECT name, relationship, caption FROM family_entries WHERE household_id = ? ORDER BY rowid",
            (household_id,),
        )
        return {**dict(profile), "sharing_revision": consent["id"], "family": [dict(person) for person in family]}

    @staticmethod
    def _family_value(row: sqlite3.Row) -> dict:
        entry_id = row["id"]
        photo_url = f"/api/household/family/{entry_id}/photo?v={row['photo_version']}" if row["photo_version"] else None
        return {
            "id": entry_id,
            "name": row["name"],
            "relationship": row["relationship"],
            "caption": row["caption"],
            "photo_url": photo_url,
        }

    def state(self, db: sqlite3.Connection, identity: HouseholdIdentity) -> dict:
        household_id = identity.household_id
        is_device = identity.role == "device"
        consent = self.sharing_enabled(db, household_id)
        result = {"role": identity.role, "household_id": household_id, "consent": consent,
                  "family": [], "devices": [], "caregivers": [], "invitations": []}
        if is_device and not consent:
            result["profile"] = {"preferred_name": "Companion", "timezone": "UTC",
                                 "form_of_address": "Companion", "setup_mode": "self"}
            return result

        result["profile"] = dict(db.execute(
            "SELECT preferred_name, timezone, form_of_address, setup_mode FROM households WHERE id = ?", (household_id,)
        ).fetchone())
        if consent and identity.can_use_memory(result["profile"]["setup_mode"]):
            setting = db.execute("SELECT enabled, revision FROM memory_settings WHERE household_id = ?", (household_id,)).fetchone()
            result["memory"] = {"enabled": bool(setting and setting["enabled"]), "revision": setting["revision"] if setting else 0}
        result["family"] = [self._family_value(row) for row in db.execute(
            """SELECT id, name, relationship, caption, photo_version FROM family_entries
               WHERE household_id = ? ORDER BY rowid""", (household_id,)
        )]
        if not is_device:
            result["devices"] = [dict(row) for row in db.execute(
                "SELECT id, label, created_at FROM devices WHERE household_id = ? AND expires_at > ? ORDER BY created_at",
                (household_id, now()),
            )]
        if identity.role == "owner":
            result["caregivers"] = [dict(row) for row in db.execute(
                """SELECT a.id, a.email FROM memberships m JOIN accounts a ON a.id = m.account_id
                   WHERE m.household_id = ? AND m.role = 'caregiver' AND m.revoked_at IS NULL ORDER BY a.email""",
                (household_id,),
            )]
            result["invitations"] = [dict(row) for row in db.execute(
                """SELECT id, expires_at FROM codes WHERE household_id = ? AND kind = 'invitation'
                   AND expires_at > ? ORDER BY expires_at""", (household_id, now())
            )]
        return result

    @staticmethod
    def forget_credential(db: sqlite3.Connection, request: Request) -> None:
        digest = token_hash(request.cookies.get(COOKIE_NAME))
        if digest:
            db.execute("DELETE FROM account_sessions WHERE token_hash = ?", (digest,))
            db.execute("DELETE FROM devices WHERE token_hash = ?", (digest,))

    def issue_account_session(self, db: sqlite3.Connection, request: Request, account_id: str) -> tuple[str, dict]:
        self.forget_credential(db, request)
        db.execute("DELETE FROM account_sessions WHERE expires_at <= ?", (now(),))
        token = secrets.token_urlsafe(32)
        digest = token_hash(token)
        db.execute("INSERT INTO account_sessions VALUES (?, ?, ?)", (digest, account_id, now() + ACCOUNT_SESSION_SECONDS))
        identity = self._identity(db, digest)
        if identity is None:
            raise HTTPException(401, "This account doesn’t have an active household.")
        return token, self.state(db, identity)

    def register(self, request: Request, values: dict) -> tuple[str, dict]:
        encoded = password_work(values["password"])
        with self.transaction(write=True) as db:
            if db.execute("SELECT id FROM accounts WHERE email = ?", (values["email"],)).fetchone():
                raise HTTPException(409, "Please sign in or choose a different account email.")
            account_id, household_id = uuid4().hex, uuid4().hex
            db.execute("INSERT INTO accounts (id, email, password_hash) VALUES (?, ?, ?)",
                       (account_id, values["email"], encoded))
            db.execute("INSERT INTO households VALUES (?, ?, ?, ?, ?)", (
                household_id, values["preferred_name"], values["timezone"],
                values["form_of_address"] or values["preferred_name"], values["setup_mode"],
            ))
            db.execute("INSERT INTO memberships VALUES (?, ?, 'owner', NULL)", (account_id, household_id))
            self.record_consent(db, household_id, account_id, values["consent"])
            return self.issue_account_session(db, request, account_id)

    def login(self, request: Request, email: str, password: str) -> tuple[str, dict]:
        with self.transaction() as db:
            account = db.execute("SELECT id, password_hash FROM accounts WHERE email = ?", (email,)).fetchone()
        recorded_hash = account["password_hash"] if account else DUMMY_PASSWORD_HASH
        verified = password_work(password, recorded_hash)
        unavailable = HTTPException(401, "That email or password didn’t work.")
        if account is None or not verified:
            raise unavailable
        refreshed = password_work(password) if PASSWORD_HASHER.check_needs_rehash(recorded_hash) else recorded_hash
        with self.transaction(write=True) as db:
            updated = db.execute(
                "UPDATE accounts SET password_hash = ? WHERE id = ? AND password_hash = ?",
                (refreshed, account["id"], recorded_hash),
            )
            if not updated.rowcount:
                raise unavailable
            return self.issue_account_session(db, request, account["id"])

    @staticmethod
    def record_consent(db: sqlite3.Connection, household_id: str, account_id: str, enabled: bool) -> None:
        db.execute(
            "INSERT INTO consents (household_id, enabled, recorded_by, recorded_at) VALUES (?, ?, ?, ?)",
            (household_id, enabled, account_id, now()),
        )

    def family_entry(self, db: sqlite3.Connection, household_id: str, entry_id: str) -> dict:
        row = db.execute(
            """SELECT id, name, relationship, caption, photo_version
               FROM family_entries WHERE id = ? AND household_id = ?""", (entry_id, household_id)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "That family entry isn’t available.")
        return self._family_value(row)

    def create_code(self, db: sqlite3.Connection, identity: HouseholdIdentity, kind: str, label: str | None = None) -> dict:
        household_id = identity.household_id
        db.execute("DELETE FROM codes WHERE expires_at <= ?", (now(),))
        if kind == "pairing":
            db.execute("DELETE FROM codes WHERE household_id = ? AND kind = 'pairing'", (household_id,))
        else:
            count = db.execute(
                "SELECT COUNT(*) FROM codes WHERE household_id = ? AND kind = 'invitation'", (household_id,)
            ).fetchone()[0]
            require_available(count, MAX_INVITATIONS, "Revoke an existing invitation before creating another.")
        lifetime = PAIRING_SECONDS if kind == "pairing" else INVITATION_SECONDS
        code, code_id, expires_at = new_code(12), uuid4().hex, now() + lifetime
        db.execute(
            "INSERT INTO codes (id, household_id, code_hash, kind, issued_by, label, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (code_id, household_id, code_hash(code, kind, 12), kind, identity.account_id, label, expires_at),
        )
        return {"id": code_id, "code": code, "expires_at": expires_at}

    @staticmethod
    def find_code(db: sqlite3.Connection, code: str, kind: str) -> sqlite3.Row:
        row = db.execute(
            "SELECT id, household_id, label, issued_by FROM codes WHERE code_hash = ? AND kind = ? AND expires_at > ?",
            (code_hash(code, kind, 12), kind, now()),
        ).fetchone()
        if row is None:
            raise HTTPException(422, "That code is invalid, expired, or already used.")
        return row

    def redeem_device(self, request: Request, code: str) -> tuple[str, dict]:
        with self.transaction(write=True) as db:
            grant = self.find_code(db, code, "pairing")
            db.execute("DELETE FROM devices WHERE expires_at <= ?", (now(),))
            count = db.execute("SELECT COUNT(*) FROM devices WHERE household_id = ?", (grant["household_id"],)).fetchone()[0]
            require_available(count, MAX_DEVICES, "Revoke a device before pairing another.")
            self.forget_credential(db, request)
            token = secrets.token_urlsafe(32)
            digest = token_hash(token)
            db.execute(
                """INSERT INTO devices (id, household_id, label, token_hash, issued_by, created_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (uuid4().hex, grant["household_id"], grant["label"], digest, grant["issued_by"],
                 now(), now() + DEVICE_SESSION_SECONDS),
            )
            db.execute("DELETE FROM codes WHERE id = ?", (grant["id"],))
            identity = HouseholdIdentity(grant["household_id"], "device", digest)
            return token, self.state(db, identity)

    def redeem_invitation(self, request: Request, code: str, email: str, password: str) -> tuple[str, dict]:
        with self.transaction() as db:
            self.find_code(db, code, "invitation")
            account = db.execute("SELECT id, password_hash FROM accounts WHERE email = ?", (email,)).fetchone()
        if account:
            if not password_work(password, account["password_hash"]):
                raise HTTPException(401, "That email or password didn’t work.")
        else:
            encoded = password_work(password)

        with self.transaction(write=True) as db:
            grant = self.find_code(db, code, "invitation")
            household_id = grant["household_id"]
            count = db.execute(
                "SELECT COUNT(*) FROM memberships WHERE household_id = ? AND role = 'caregiver' AND revoked_at IS NULL",
                (household_id,),
            ).fetchone()[0]
            require_available(count, MAX_CAREGIVERS, "This household already has the maximum number of caregivers.")
            current_account = db.execute("SELECT id, password_hash FROM accounts WHERE email = ?", (email,)).fetchone()
            if current_account != account:
                raise HTTPException(409, "The account changed. Please try again.")
            if account:
                account_id = account["id"]
                revived = db.execute(
                    """UPDATE memberships SET revoked_at = NULL WHERE account_id = ? AND household_id = ?
                       AND role = 'caregiver' AND revoked_at IS NOT NULL""", (account_id, household_id)
                )
                if not revived.rowcount:
                    raise HTTPException(409, "This email already belongs to a household account.")
            else:
                account_id = uuid4().hex
                db.execute("INSERT INTO accounts (id, email, password_hash) VALUES (?, ?, ?)", (account_id, email, encoded))
                db.execute("INSERT INTO memberships VALUES (?, ?, 'caregiver', NULL)", (account_id, household_id))
            db.execute("DELETE FROM codes WHERE id = ?", (grant["id"],))
            return self.issue_account_session(db, request, account_id)

    def create_recovery_code(self, db: sqlite3.Connection, account_id: str) -> dict:
        code = new_code(24)
        expires_at = now() + RECOVERY_SECONDS
        db.execute("UPDATE accounts SET recovery_hash = ?, recovery_expires_at = ? WHERE id = ?",
                   (code_hash(code, "recovery", 24), expires_at, account_id))
        return {"code": code, "expires_at": expires_at}

    def recover_account(self, request: Request, code: str, email: str, password: str) -> tuple[str, dict]:
        digest = code_hash(code, "recovery", 24)
        credential = (email, digest)
        query = """SELECT a.id FROM accounts a JOIN memberships m ON m.account_id = a.id
                   WHERE a.email = ? AND a.recovery_hash = ? AND a.recovery_expires_at > ? AND m.revoked_at IS NULL"""
        invalid = HTTPException(422, "That recovery code is invalid, expired, or already used.")
        with self.transaction() as db:
            if db.execute(query, (*credential, now())).fetchone() is None:
                raise invalid
        encoded = password_work(password)
        with self.transaction(write=True) as db:
            account = db.execute(query, (*credential, now())).fetchone()
            if account is None:
                raise invalid
            db.execute("UPDATE accounts SET password_hash = ?, recovery_hash = NULL, recovery_expires_at = NULL WHERE id = ?",
                       (encoded, account["id"]))
            db.execute("DELETE FROM account_sessions WHERE account_id = ?", (account["id"],))
            return self.issue_account_session(db, request, account["id"])
