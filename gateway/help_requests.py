"""Recognize requests for human help and answer with the household's trusted contacts.

The wording below is a draft. PROJECT_PLAN.md ("What if someone needs help?") requires review by a
dementia-care professional and pilot households before real use. Daylily never claims to place a
call, monitor the person or dispatch help: on a screen it offers the trusted contacts the family
approved, and it points to emergency services when someone may be hurt or in danger.
"""

import re
import unicodedata
from collections.abc import Sequence
from typing import Literal, Protocol

HelpKind = Literal["emergency", "contact"]
Channel = Literal["browser", "phone"]

EMERGENCY = re.compile(
    r"\b(?:i (?:have )?fell|i(?: have|'ve)? fallen|fell down|i(?: am|'m) (?:hurt|injured|bleeding|in pain)"
    r"|(?:i )?can(?:not|'t)? (?:breathe|get up)|chest (?:pain|hurts)|call (?:911|nine one one|an ambulance)"
    r"|emergency|ambulance|(?:is|someone's|somebody's) (?:in|breaking into) (?:my|the) (?:house|home)"
    r"|there is a fire|(?:my|the) house is on fire|i smell (?:smoke|gas))\b"
)
CONTACT = re.compile(
    r"\b(?:help me|i need (?:some )?help|can you help|get (?:me )?help|call (?:my|someone|somebody|a person)"
    r"|phone (?:my|someone|somebody)|ring (?:my|someone|somebody)"
    r"|(?:talk|speak) (?:to|with) (?:a (?:real )?person|someone|somebody|a human|my family)"
    r"|i(?: am|'m) (?:scared|frightened|afraid|lost|worried)|i don't know where i am|i want to go home)\b"
)


class Contact(Protocol):
    name: str
    relationship: str


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return " ".join(re.findall(r"[^\W_]+(?:'[^\W_]+)*", text))


def _relationship(value: str) -> str:
    """Caregivers often type "Daughter"; mid-sentence it reads as "your daughter"."""
    return value[:1].lower() + value[1:] if value[:1].isupper() and not value[1:2].isupper() else value


def help_kind(text: str) -> HelpKind | None:
    query = _normalize(text)
    if EMERGENCY.search(query):
        return "emergency"
    if CONTACT.search(query):
        return "contact"
    return None


def help_reply(kind: HelpKind, contacts: Sequence[Contact], *, channel: Channel = "browser") -> str:
    if channel == "phone":
        if kind == "emergency":
            return "If you’re hurt or in danger, please hang up and call 911 now. I can’t call for you."
        if len(contacts) == 1:
            person = contacts[0]
            return (f"I can’t connect calls. Please hang up and call {person.name}, your {_relationship(person.relationship)}, "
                    "or ask someone nearby.")
        return "I can’t connect calls. Please hang up and call someone you trust, or ask someone nearby."

    if kind == "emergency":
        reply = "If you’re hurt or in danger, please call 911 now or ask someone nearby for help. I can’t call for you."
        return f"{reply} Your trusted contacts are on the screen." if contacts else reply
    if not contacts:
        return ("I can’t place calls myself. Please ask someone nearby. "
                "Your family can add trusted contacts to Daylily.")
    if len(contacts) == 1:
        person = contacts[0]
        return f"I can help you reach someone. Tap Call {person.name} to phone your {_relationship(person.relationship)}."
    return "I can help you reach someone. Your trusted contacts are on the screen. Tap a name to call."
