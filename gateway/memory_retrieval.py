"""Rank one household's already-authorized notes for a question: keyword-only or hybrid.

Callers select the authenticated household and check that memory is permitted *before* calling
anything here (PROJECT_PLAN "Memory that the person controls"); these functions only rank the
bounded list they are given. Vectors are optional: a note without a current vector still competes
on its keywords, and with no query vector at all the original keyword recall applies unchanged.
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from .settings import EmbeddingSettings

Note = Mapping[str, Any]

HOBBY = re.compile(r"^i (?:really )?(?:like|love|enjoy|collect|play|grow)\b")


@dataclass(frozen=True)
class ScoredNote:
    note: Note
    score: float
    lexical: float
    semantic: float | None


def _note_terms(content: str) -> set[str]:
    from .personal_memory import normalized, tokens  # Deferred: personal_memory imports this module.

    terms = tokens(content)
    if HOBBY.match(normalized(content)):
        terms.add("hobby")
    return terms


def lexical_score(query: str, content: str) -> float:
    """Share of the question's meaningful words found in the note, using the keyword recall's rules."""
    from .personal_memory import tokens

    terms = tokens(query)
    if not terms:
        return 0.0
    overlap = terms & _note_terms(content)
    if not overlap or 3 * len(overlap) < 2 * len(terms):
        return 0.0
    if overlap <= {"favorite", "like", "name"} and len(terms) > len(overlap):
        return 0.0
    return len(overlap) / len(terms)


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _semantic(similarity: float, floor: float) -> float:
    """Map cosine similarity onto 0..1, treating anything at or below the floor as unrelated."""
    return max(0.0, (similarity - floor) / (1 - floor)) if floor < 1 else 0.0


def rank(query: str, notes: Sequence[Note], *, settings: EmbeddingSettings,
         query_vector: Sequence[float] | None = None,
         note_vectors: Mapping[str, Sequence[float]] | None = None) -> list[ScoredNote]:
    """Every note with a positive score, best first. Ties keep the order of `notes`."""
    note_vectors = note_vectors or {}
    weight = settings.semantic_weight
    scored = []
    for note in notes:
        lexical = lexical_score(query, note["content"])
        vector = note_vectors.get(note["id"]) if query_vector is not None else None
        if vector is None:
            semantic = None
            score = lexical
        else:
            semantic = _semantic(cosine(query_vector, vector), settings.semantic_floor)
            # Meaning can add evidence but never outweighs a clear keyword match.
            score = max(lexical, weight * semantic + (1 - weight) * lexical)
        if score > 0:
            scored.append(ScoredNote(note, score, lexical, semantic))
    return sorted(scored, key=lambda item: item.score, reverse=True)


def choose(query: str, notes: Sequence[Note], *, settings: EmbeddingSettings,
           query_vector: Sequence[float] | None = None,
           note_vectors: Mapping[str, Sequence[float]] | None = None) -> list[Note]:
    """[] when nothing is supported, one note when it clearly wins, several when the best are close.

    The caller quotes a single note, asks which one when there are several, and says it is not
    sure when there are none: weak evidence never becomes an answer.
    """
    if query_vector is None:
        from .personal_memory import find_notes

        return find_notes(query, list(notes))
    return choose_from_ranked(
        rank(query, notes, settings=settings, query_vector=query_vector, note_vectors=note_vectors), settings,
    )


def choose_from_ranked(ranked: Sequence[ScoredNote], settings: EmbeddingSettings) -> list[Note]:
    """The decision step of `choose`, for an existing ranking (used by the evaluation sweep)."""
    if not ranked or ranked[0].score < settings.min_score:
        return []
    best = ranked[0].score
    return [item.note for item in ranked if item.score >= settings.min_score and best - item.score <= settings.margin]


def relevant(query: str, notes: Sequence[Note], *, settings: EmbeddingSettings, limit: int = 5,
             query_vector: Sequence[float] | None = None,
             note_vectors: Mapping[str, Sequence[float]] | None = None) -> list[Note]:
    """A few notes for the conversation model: supported matches first, then the most recent ones."""
    ranked = rank(query, notes, settings=settings, query_vector=query_vector, note_vectors=note_vectors)
    threshold = settings.min_score if query_vector is not None else 0.0
    chosen = [item.note for item in ranked if item.score > threshold][:limit]
    chosen_ids = {note["id"] for note in chosen}
    for note in notes:  # `notes` arrive newest first
        if len(chosen) >= limit:
            break
        if note["id"] not in chosen_ids:
            chosen.append(note)
            chosen_ids.add(note["id"])
    return chosen


# --- Stored vectors ---------------------------------------------------------------------------
# A note's vector is stored on the note itself with the model id and the note version it was made
# from. Editing a note clears it and deleting the note deletes it, so a stale or deleted note can
# never answer by meaning. Missing vectors are filled lazily, outside the household write lock.

VECTOR_FIELDS = ["embedding", "embedding_model", "embedding_version"]


class NoteRetriever:
    """Hybrid recall for one gateway. `embedder` follows gateway.embeddings.Embedder."""

    def __init__(self, embedder, settings: EmbeddingSettings):
        self._embedder = embedder
        self.settings = settings

    def _current(self, note: Note) -> Sequence[float] | None:
        if note.get("embedding_model") == self._embedder.model_id and note.get("embedding_version") == note.get("version"):
            vector = note.get("embedding")
            return vector if isinstance(vector, list) and vector else None
        return None

    def vectors(self, store, household: str, notes: Sequence[Note]) -> dict[str, Sequence[float]]:
        """Current vectors for these notes, embedding (and saving) any that are missing or stale."""
        vectors = {note["id"]: vector for note in notes if (vector := self._current(note)) is not None}
        missing = [note for note in notes if note["id"] not in vectors]
        if not missing:
            return vectors
        embedded = self._embedder.embed_documents([note["content"] for note in missing])
        if not embedded or len(embedded) != len(missing):
            return vectors
        with store.transaction(write=True) as db:
            for note, vector in zip(missing, embedded):
                # Only the exact version that was embedded receives the vector.
                db.personal_memories.update_one(
                    {"household_id": household, "id": note["id"], "version": note["version"]},
                    {"$set": {"embedding": vector, "embedding_model": self._embedder.model_id,
                              "embedding_version": note["version"]}},
                )
        vectors.update({note["id"]: vector for note, vector in zip(missing, embedded)})
        return vectors

    def query_vector(self, text: str) -> Sequence[float] | None:
        return self._embedder.embed_query(text)

    def choose(self, store, household: str, query: str, notes: Sequence[Note]) -> list[Note]:
        query_vector = self.query_vector(query)
        if query_vector is None:
            return choose(query, notes, settings=self.settings)
        return choose(query, notes, settings=self.settings, query_vector=query_vector,
                      note_vectors=self.vectors(store, household, notes))

    def relevant(self, store, household: str, query: str, notes: Sequence[Note], limit: int = 5) -> list[Note]:
        query_vector = self.query_vector(query) if query.strip() else None
        vectors = self.vectors(store, household, notes) if query_vector is not None else None
        return relevant(query, notes, settings=self.settings, limit=limit,
                        query_vector=query_vector, note_vectors=vectors)
