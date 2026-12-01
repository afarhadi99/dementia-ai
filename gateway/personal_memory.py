"""Opt-in personal notes for a household's single companion profile."""

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from pymongo import DESCENDING

from .atlas_memory import AtlasNoteRetriever
from .conversation import ConversationError, Message
from .household_store import (
    Document,
    HouseholdIdentity,
    HouseholdStore,
    Transaction,
    now,
)
from .households import HouseholdRoute
from .memory_retrieval import VECTOR_FIELDS, NoteRetriever, relevant
from .profile_voice import MEDICATION, MEDICATION_REPLY
from .settings import EmbeddingSettings

MAX_NOTES = 200
MAX_NOTE_LENGTH = 300
DISABLED = "Memory is off. You can turn it on in My memories."
NO_MATCH = "I don’t have a saved memory about that."
AMBIGUOUS = "I remember a few things about that. Which one would you like to talk about?"
SAVE = re.compile(r"^(?:please )?remember(?:\s+that\b|\s+this\b[:,]?)?\s+(?P<note>.+)$", re.IGNORECASE)
PERSONAL = re.compile(
    r"^(?:i (?:really |used to )?(?:like|love|enjoy|prefer|grow|play|collect|work(?:ed)?|live(?:d)?|grew up)\b"
    r"|(?:i|we) (?:went to|visited|met|sang|baked|made|walked|travelled to|traveled to)\b"
    r"|i (?:used to be|was born|was an?|have an? (?:dog|cat|pet|bird) (?:named|called))\b"
    r"|my favou?rite\b|my .{1,45}['’]s name is\b)",
    re.IGNORECASE,
)
PREFERENCE = re.compile(
    r"^i (?:really )?(?:(?:don't|do not|no longer) )?(?:like|love|enjoy) (.+)$", re.IGNORECASE
)
SINGLE_TOPIC = re.compile(
    r"^my (favou?rite [\w -]{1,40}?|[\w -]{1,32}['’]s name) (?:is|was)\s+", re.IGNORECASE
)
SENSITIVE = re.compile(
    r"\b(?:password|passcode|pin|bank account|social security|credit card)\b|\b\d{3}-\d{2}-\d{4}\b"
    r"|\b(?:i (?:take|inject)|take your|prescribed|diagnosed with|allergic to)\b"
    r"|^(?:to )?(?:take|inject|swallow|double|skip|stop taking)\b",
    re.IGNORECASE,
)
NEGATED = re.compile(r"\b(?:do not|don't|dont|never) (?:remember|save|store|keep)\b", re.IGNORECASE)
FORGET = re.compile(r"^(?:please )?forget\s+(?:about\s+)?(.+)$", re.IGNORECASE)
QUESTION = re.compile(
    r"^(?:who|what|when|where|which|how|do|did|can you|could you|tell me|remind me|do you remember)\b",
    re.IGNORECASE,
)
COMMON_QUERY_WORDS = """
i me my mine you your yours we us our is was are were a an the to of at for from in on with about
that this have has had do did does what who where when which how can could would please tell
said say told mentioned remember recall saved memory memories remind again actually it something used really kind
"""
STOPWORDS = set(COMMON_QUERY_WORDS.split())
WORDS = {
    "favourite": "favorite",
    "colour": "color",
    "colours": "color",
    "colors": "color",
    "liked": "like",
    "likes": "like",
    "love": "like",
    "enjoy": "like",
    "enjoyed": "like",
    "loved": "like",
    "went": "go",
    "visited": "visit",
    "walked": "walk",
    "baked": "bake",
    "made": "make",
    "growing": "grow",
    "grew": "grow",
    "gardening": "garden",
    "tomatoes": "tomato",
    "flowers": "flower",
    "played": "play",
    "playing": "play",
    "music": "music",
    "job": "work",
    "worked": "work",
    "working": "work",
    "career": "work",
    "named": "name",
    "called": "name",
    "lived": "live",
    "living": "live",
    "hobbies": "hobby",
    "interest": "hobby",
    "interests": "hobby",
    "born": "birth",
    "birthplace": "birth",
    "hometown": "childhood",
}


def clean(text: str) -> str:
    return " ".join(text.split()).strip(" .!?")


def normalized(text: str) -> str:
    return (
        clean(text).casefold().replace("’", "'").replace("favourite", "favorite").replace("colour", "color")
    )


def tokens(text: str) -> set[str]:
    phrase = normalized(text).replace("grew up", "childhood").replace("grow up", "childhood")
    return {
        WORDS.get(word, word)
        for word in re.findall(r"[\w]+", phrase)
        if word not in STOPWORDS and len(word) > 1
    }


def topic_for(note: str) -> str:
    key = normalized(note)
    slot = SINGLE_TOPIC.match(key)
    if slot:
        return "slot:" + slot[1]
    preference = PREFERENCE.fullmatch(key)
    if preference:
        activity = preference[1].removesuffix(" anymore").removesuffix(" any more")
        return "interest:" + hashlib.sha256(activity.encode()).hexdigest()
    return "note:" + hashlib.sha256(key.encode()).hexdigest()


def find_notes(query: str, notes: list[Document], *, exact_terms: bool = False) -> list[Document]:
    """Rank a bounded, already authorized list. A tied best result stays ambiguous."""
    terms = tokens(query)
    if not terms:
        return []
    scored = []
    for row in notes:
        note_terms = tokens(row["content"])
        if re.match(r"^i (?:really )?(?:like|love|enjoy|collect|play|grow)\b", normalized(row["content"])):
            note_terms.add("hobby")
        overlap = terms & note_terms
        if exact_terms and overlap != terms:
            continue
        if not overlap or 3 * len(overlap) < 2 * len(terms):
            continue
        if overlap <= {"favorite", "like", "name"} and len(terms) > len(overlap):
            continue
        scored.append((len(overlap), row))
    best = max((score for score, _ in scored), default=0)
    return [row for score, row in scored if score == best]


def setting(db: Transaction, household: str) -> tuple[bool, int]:
    row = db.memory_settings.find_one({"household_id": household}, ["enabled", "revision"])
    return (bool(row["enabled"]), row["revision"]) if row else (False, 0)


def update_setting(db: Transaction, household: str, enabled: bool) -> None:
    # Upserting with $inc starts from 0, so a new setting begins at revision 1.
    db.memory_settings.update_one(
        {"household_id": household}, {"$set": {"enabled": bool(enabled)}, "$inc": {"revision": 1}}, upsert=True,
    )
    if not enabled:
        db.memory_search_documents.delete_many({"household_id": household})


def participant_access(store, db, identity):
    consent = store.latest_consent(db, identity.household_id)
    if not consent or not consent["enabled"]:
        raise HTTPException(403, "Profile sharing is paused.")
    mode = db.households.find_one({"id": identity.household_id}, ["setup_mode"])["setup_mode"]
    return identity.can_use_memory(mode), consent["id"]


NOTE_FIELDS = ["id", "content", "created_at", "updated_at", "version"]
UNSET_VECTOR = {"embedding": "", "embedding_model": "", "embedding_version": ""}


def notes_for(db: Transaction, household: str, *, with_vectors: bool = False) -> list[Document]:
    fields = NOTE_FIELDS + VECTOR_FIELDS if with_vectors else NOTE_FIELDS
    return list(db.personal_memories.find(
        {"household_id": household}, fields, sort=[("updated_at", DESCENDING), ("_id", DESCENDING)],
    ))


def safe_note(note):
    return bool(
        note
        and len(note) <= MAX_NOTE_LENGTH
        and not (MEDICATION.search(normalized(note)) or SENSITIVE.search(note))
    )


@dataclass
class TurnMemory:
    store: HouseholdStore
    authorize: Callable[[Transaction], HouseholdIdentity]
    revision: int
    sharing_revision: int
    retriever: NoteRetriever | AtlasNoteRetriever | None = None

    @classmethod
    def open(cls, store, authorize, retriever: NoteRetriever | AtlasNoteRetriever | None = None):
        with store.transaction() as db:
            identity = authorize(db)
            allowed, sharing_revision = participant_access(store, db, identity)
            if not allowed:
                return None
            return cls(store, authorize, setting(db, identity.household_id)[1], sharing_revision, retriever)

    def check(self, db):
        identity = self.authorize(db)
        allowed, sharing_revision = participant_access(self.store, db, identity)
        enabled, revision = setting(db, identity.household_id)
        if not allowed or revision != self.revision or sharing_revision != self.sharing_revision:
            raise ConversationError(410, "Your memory settings or notes changed. Please try again.")
        return identity.household_id, enabled

    def revalidate(self):
        with self.store.transaction() as db:
            self.check(db)

    def model_notes(self, query: str = "", limit: int = 5) -> tuple[str, ...]:
        """A few of the person's own notes for the conversation model, only while memory is on:
        the ones relevant to this turn first, then the most recent."""
        with self.store.transaction() as db:
            household, enabled = self.check(db)
            if not enabled:
                return ()
            rows = notes_for(db, household, with_vectors=isinstance(self.retriever, NoteRetriever))
        if isinstance(self.retriever, AtlasNoteRetriever):
            chosen = self.retriever.relevant(self.store, household, query, rows, limit, authorize=self.check)
        elif self.retriever is not None:
            chosen = self.retriever.relevant(self.store, household, query, rows, limit)
        else:
            chosen = relevant(query, rows, settings=EmbeddingSettings(), limit=limit)
        self.revalidate()
        return tuple(row["content"] for row in chosen)

    def forget_note(self, db, household, target, history):
        rows = notes_for(db, household)
        if target in {"that", "this", "it"}:
            last = history[-1]["content"] if history else ""
            matches = [row for row in rows if f"“{row['content']}”" in last]
        else:
            matches = [row for row in rows if normalized(row["content"]) == target] or find_notes(
                target, rows, exact_terms=True
            )
        if len(matches) != 1:
            return "Please choose the note to forget in My memories."
        db.personal_memories.delete_one({"household_id": household, "id": matches[0]["id"]})
        db.memory_search_documents.delete_one({"household_id": household, "note_id": matches[0]["id"]})
        update_setting(db, household, True)
        self.revision += 1
        return "I’ve forgotten that note."

    def save_note(self, db, household, candidate, session_id):
        note = clean(candidate)
        if not safe_note(note):
            return "I can remember a short personal interest or story. Please leave out medicines and private codes."
        topic = topic_for(note)
        old = db.personal_memories.find_one({"household_id": household, "topic": topic}, ["id", "content"])
        if old and normalized(old["content"]) == normalized(note):
            return f"I already remember: “{old['content']}”."
        if not old and db.personal_memories.count_documents({"household_id": household}) >= MAX_NOTES:
            return "My memories is full. You can remove an older note there."
        timestamp = now()
        # $inc on an upsert starts from 0, so a new note begins at version 1.
        db.personal_memories.update_one(
            {"household_id": household, "topic": topic},
            {
                "$set": {
                    "content": note,
                    "source_session": hashlib.sha256(session_id.encode()).hexdigest(),
                    "updated_at": timestamp,
                },
                "$inc": {"version": 1},
                "$setOnInsert": {"id": uuid4().hex, "created_at": timestamp},
                "$unset": UNSET_VECTOR,
            },
            upsert=True,
        )
        if old:
            db.memory_search_documents.delete_one({"household_id": household, "note_id": old["id"]})
            update_setting(db, household, True)
            self.revision += 1
        return f"I’ll remember: “{note}”."

    def reply(self, text: str, history: list[Message], baseline: str, *, session_id: str) -> str:
        if baseline == MEDICATION_REPLY:
            return baseline
        phrase = clean(text)
        key = normalized(phrase)
        if NEGATED.search(key):
            return "I won’t save that."
        if key in {"remember", "remember that", "remember this", "please remember this"}:
            return (
                "What would you like me to remember? You can say, “Remember that,” followed by a short note."
            )
        clarifying = bool(history and history[-1]["content"] == AMBIGUOUS)
        question = text.rstrip().endswith("?") or QUESTION.match(key) or key.startswith("remember when ")
        explicit = SAVE.fullmatch(phrase) if not question else None
        statement = re.sub(r"^actually[, ]+", "", phrase, flags=re.IGNORECASE)
        candidate = None
        if explicit:
            candidate = explicit["note"]
        elif not question and (PERSONAL.match(statement) or PREFERENCE.match(normalized(statement))):
            candidate = statement
        forget = FORGET.match(key)
        pause = key in {"turn memory off", "pause memory", "stop remembering"}
        if not (candidate or forget or question or pause or clarifying):
            return baseline
        recall_rows = None
        with self.store.transaction(write=bool(candidate or forget or pause)) as db:
            household, enabled = self.check(db)
            if pause:
                if enabled:
                    update_setting(db, household, False)
                    self.revision += 1
                return "Memory is off. Your saved notes are available in My memories."
            if not enabled:
                return DISABLED if explicit or forget or "remember" in key else baseline
            if forget:
                return self.forget_note(db, household, forget[1], history)
            if candidate:
                return self.save_note(db, household, candidate, session_id)
            # Confirmed profile facts and the ordinary greeting retain precedence.
            if not baseline.startswith("I’m not sure"):
                return baseline
            rows = notes_for(db, household, with_vectors=isinstance(self.retriever, NoteRetriever))
            if key in {
                "what do you remember",
                "what do you remember about me",
                "what did i tell you",
                "what did we talk about",
            }:
                return self.answer(rows[:1], key, baseline)
            if self.retriever is None:
                return self.answer(find_notes(phrase, rows), key, baseline)
            recall_rows = rows
        # A note deleted meanwhile bumps the memory revision, and the turn is then discarded (410).
        if isinstance(self.retriever, AtlasNoteRetriever):
            matches = self.retriever.choose(self.store, household, phrase, recall_rows, authorize=self.check)
        else:
            matches = self.retriever.choose(self.store, household, phrase, recall_rows)
        self.revalidate()
        return self.answer(matches, key, baseline)

    @staticmethod
    def answer(matches: list[Document], key: str, baseline: str) -> str:
        if len(matches) == 1:
            return f"You told me: “{matches[0]['content']}”."
        if matches:
            return AMBIGUOUS
        return NO_MATCH if "remember" in key else baseline


class MemorySwitch(BaseModel):
    enabled: bool


class EditMemory(BaseModel):
    content: str = Field(min_length=1, max_length=MAX_NOTE_LENGTH)
    version: int = Field(ge=1)


def memory_router(store: HouseholdStore):
    router = APIRouter(prefix="/api/household/memory", route_class=HouseholdRoute)

    def household_for(db, request):
        identity = store.authorize(db, request)
        allowed, _ = participant_access(store, db, identity)
        if not allowed:
            raise HTTPException(403, "Personal memory is available on the person’s companion.")
        return identity.household_id

    @router.get("")
    def review(request: Request):
        with store.transaction() as db:
            household = household_for(db, request)
            enabled, _ = setting(db, household)
            return {"enabled": enabled, "notes": notes_for(db, household)}

    @router.put("")
    def configure(body: MemorySwitch, request: Request):
        with store.transaction(write=True) as db:
            household = household_for(db, request)
            if setting(db, household)[0] != body.enabled:
                update_setting(db, household, body.enabled)
        return Response(status_code=204)

    @router.patch("/{note_id}")
    def correct(note_id: str, body: EditMemory, request: Request):
        note = clean(body.content)
        if not safe_note(note):
            raise HTTPException(422, "Use a short personal note without medicines or private codes.")
        with store.transaction(write=True) as db:
            household = household_for(db, request)
            topic = topic_for(note)
            current = {"household_id": household, "id": note_id, "version": body.version}
            changed = HTTPException(409, "That note changed. Reopen My memories to review it.")
            if db.personal_memories.find_one(current, ["id"]) is None:
                raise changed
            # A duplicate-key error would abort the whole transaction, so check the topic first.
            # Writers are serialized, so nothing can claim the topic between this check and the update.
            if db.personal_memories.find_one(
                {"household_id": household, "topic": topic, "id": {"$ne": note_id}}, ["id"],
            ):
                raise HTTPException(409, "Another note already covers that topic.")
            updated = db.personal_memories.update_one(
                current, {"$set": {"content": note, "topic": topic, "updated_at": now()}, "$inc": {"version": 1},
                          "$unset": UNSET_VECTOR},
            )
            if not updated.matched_count:
                raise changed
            db.memory_search_documents.delete_one({"household_id": household, "note_id": note_id})
            update_setting(db, household, setting(db, household)[0])
        return Response(status_code=204)

    @router.delete("/{note_id}")
    def remove(note_id: str, request: Request):
        with store.transaction(write=True) as db:
            household = household_for(db, request)
            if db.personal_memories.delete_one({"household_id": household, "id": note_id}).deleted_count:
                db.memory_search_documents.delete_one({"household_id": household, "note_id": note_id})
                update_setting(db, household, setting(db, household)[0])
        return Response(status_code=204)

    return router
