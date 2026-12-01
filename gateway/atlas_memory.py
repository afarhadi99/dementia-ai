"""Atlas-managed embeddings for authorized, versioned memory notes."""

import asyncio
import logging
import math
from uuid import uuid4

from pymongo import timeout
from pymongo.errors import PyMongoError
from pymongo.operations import SearchIndexModel
from starlette.concurrency import run_in_threadpool

from .memory_retrieval import ScoredNote, _semantic, choose_from_ranked, lexical_score

logger = logging.getLogger(__name__)
COLLECTION = "memory_search_documents"
MIN_SIMILARITY = 0.45


def index_model(name: str) -> SearchIndexModel:
    return SearchIndexModel(name=name, type="vectorSearch", definition={"fields": [
        {"type": "autoEmbed", "modality": "text", "path": "content", "model": "voyage-4", "similarity": "cosine"},
        {"type": "filter", "path": "household_id"},
    ]})


def search_pipeline(index: str, household: str, query: str, limit: int) -> list[dict]:
    return [
        {"$vectorSearch": {"index": index, "path": "content", "query": {"text": query},
                           "filter": {"household_id": {"$eq": household}}, "exact": True, "limit": limit}},
        {"$project": {"_id": 1, "score": {"$meta": "vectorSearchScore"}}},
    ]


class AtlasNoteRetriever:
    def __init__(self, settings):
        self.settings = settings
        self.status = "checking"

    async def monitor_index(self, store, *, create: bool):
        model = index_model(self.settings.atlas_index)
        while True:
            try:
                if create:
                    await run_in_threadpool(store.initialize)
                self.status = await run_in_threadpool(store.memory_search_index, self.settings.atlas_index,
                                                      model if create else None)
            except PyMongoError as error:
                self.status = "unavailable"
                logger.debug("Atlas index inspection failed (%s)", type(error).__name__)
            await asyncio.sleep(30)

    def _rank(self, store, household, query, notes, authorize):
        if self.status != "ready" or not query.strip() or not notes:
            return None
        # The initial snapshot authorized these note versions. Check it again in a write
        # transaction before publishing anything to Atlas's asynchronous search index.
        with store.transaction(write=True) as db:
            current_household, enabled = authorize(db)
            if current_household != household or not enabled:
                return None
            by_version = {(note["id"], note["version"]): note for note in notes}
            publications = {}
            for row in db.memory_search_documents.find({"household_id": household}):
                note = by_version.get((row["note_id"], row["version"]))
                if note is not None:
                    publications[row["publication_id"]] = note
            existing = {note["id"] for note in publications.values()}
            missing = []
            for note in notes:
                if note["id"] in existing:
                    continue
                publication_id = uuid4().hex
                publications[publication_id] = note
                missing.append({"_id": publication_id, "publication_id": publication_id,
                                "household_id": household, "note_id": note["id"],
                                "version": note["version"], "content": note["content"]})
            if missing:
                db.memory_search_documents.insert_many(missing)
        try:
            with timeout(self.settings.timeout_seconds):
                hits = store.search_memory(search_pipeline(
                    self.settings.atlas_index, household, query.strip(), len(publications),
                ))
        except PyMongoError as error:
            logger.debug("Atlas memory search unavailable (%s)", type(error).__name__)
            return None
        # Only score versions present in both the authorized snapshot and MongoDB's primary
        # collection. Never use text returned by an eventually consistent search index.
        similarity = {}
        for hit in hits:
            note, score = publications.get(hit["_id"]), hit.get("score")
            if note and isinstance(score, (int, float)) and math.isfinite(score) and 0 <= score <= 1:
                cosine = 2 * score - 1
                if cosine >= MIN_SIMILARITY:
                    similarity[note["id"]] = cosine
        scored = []
        for note in notes:
            lexical = lexical_score(query, note["content"])
            cosine = similarity.get(note["id"])
            semantic = _semantic(cosine, self.settings.semantic_floor) if cosine is not None else None
            weight = self.settings.semantic_weight
            score = max(lexical, weight * (semantic or 0) + (1 - weight) * lexical)
            if score > 0:
                scored.append(ScoredNote(note, score, lexical, semantic))
        return sorted(scored, key=lambda item: item.score, reverse=True)

    def choose(self, store, household, query, notes, *, authorize):
        from .personal_memory import find_notes

        ranked = self._rank(store, household, query, notes, authorize)
        return find_notes(query, list(notes)) if ranked is None else choose_from_ranked(ranked, self.settings)

    def relevant(self, store, household, query, notes, limit=5, *, authorize):
        return self.choose(store, household, query, notes, authorize=authorize)[:limit]
