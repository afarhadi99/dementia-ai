"""Twilio voice configuration and authentication of provider callbacks."""

import os
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlsplit

from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException, Request
from twilio.request_validator import RequestValidator

from .household_store import PASSWORD_HASHER

E164 = re.compile(r"\+[1-9][0-9]{1,14}")
PIN = re.compile(r"[0-9]{6}")


@dataclass(frozen=True)
class PhoneConfig:
    account_sid: str
    auth_token: str = field(repr=False)
    number: str
    public_base: str
    outbound_enabled: bool = False
    allowed_numbers: frozenset[str] = field(default_factory=frozenset, repr=False)
    max_calls_per_day: int = 12
    max_active_calls: int = 1

    def url(self, path: str) -> str:
        return self.public_base + path

    @classmethod
    def from_environment(cls):
        sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        secret = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        number = os.getenv("TWILIO_PHONE_NUMBER", "").strip()
        base = os.getenv("PHONE_PUBLIC_BASE_URL", "").strip().rstrip("/")
        outbound = os.getenv("PHONE_OUTBOUND_ENABLED", "").strip() == "1"
        if not base and sid and secret and number:
            base = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
        if not base and not outbound:
            return None
        origin = urlsplit(base)
        if (origin.scheme != "https" or not origin.hostname or origin.username is not None
                or origin.password is not None or origin.path or origin.query or origin.fragment):
            raise ValueError("PHONE_PUBLIC_BASE_URL must be the public HTTPS origin of the gateway.")
        if not re.fullmatch(r"AC[0-9a-fA-F]{32}", sid) or not secret or not E164.fullmatch(number):
            raise ValueError("Set the Twilio account SID, auth token and voice-capable E.164 phone number.")
        allowed = frozenset(value.strip() for value in os.getenv("PHONE_ALLOWED_NUMBERS", "").split(",") if value.strip())
        if any(not E164.fullmatch(value) or value == number for value in allowed) or (outbound and not allowed):
            raise ValueError("Configure approved recipient numbers in PHONE_ALLOWED_NUMBERS before enabling calls.")
        daily = int(os.getenv("PHONE_MAX_CALLS_PER_DAY", "12"))
        concurrent = int(os.getenv("PHONE_MAX_ACTIVE_CALLS", "1"))
        if not 1 <= daily <= 1000 or not 1 <= concurrent <= 20:
            raise ValueError("Call limits must be 1–1000 per day and 1–20 active calls.")
        return cls(sid, secret, number, base, outbound, allowed, daily, concurrent)


def verify_phone_pin(pin: str, pin_hash: str) -> bool:
    if not PIN.fullmatch(pin) or not pin_hash:
        return False
    try:
        return PASSWORD_HASHER.verify(pin_hash, pin)
    except (InvalidHashError, VerificationError):
        return False


async def signed_phone_form(request: Request, config: PhoneConfig | None) -> dict[str, str]:
    if config is None:
        raise HTTPException(503, "Telephone service is unavailable.")
    signature = request.headers.get("X-Twilio-Signature", "")
    if not signature or request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/x-www-form-urlencoded":
        raise HTTPException(403, "Invalid telephone callback.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 32 * 1024:
            raise HTTPException(413, "Callback is too large.")
        body.extend(chunk)
    try:
        pairs = parse_qsl(body.decode("utf-8"), keep_blank_values=True, max_num_fields=150, errors="strict")
        path = request.scope["raw_path"].decode("ascii")
        query = request.scope["query_string"].decode("ascii")
        url = config.url(path) + ("?" + query if query else "")
        form = dict(pairs)
        valid = len(form) == len(pairs) and RequestValidator(config.auth_token).validate(url, form, signature)
    except (ValueError, UnicodeError):
        valid = False
    if not valid or form.get("AccountSid") != config.account_sid:
        raise HTTPException(403, "Invalid telephone callback.")
    return form
