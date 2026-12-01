"""End-to-end semantic recall through the companion API, with a deterministic fake embedder.

The fake maps words onto a few hand-picked concepts so paraphrases land near their notes. It tests
the plumbing (storage, invalidation, scoping, fallback), not the quality of any real model; that is
what scripts/eval_memory_recall.py measures with a configured provider.
"""

import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from gateway.app import create_app
from gateway.atlas_memory import AtlasNoteRetriever, index_model
from gateway.memory_retrieval import NoteRetriever
from gateway.providers import DemoProvider
from gateway.settings import EmbeddingSettings
from gateway.testing import temporary_store

MEMORY = "/api/household/memory"
PASSWORD = "for tests only 123"
CONCEPTS = {
    "car": {"car", "drive", "drove", "beetle", "vehicle", "automobile"},
    "garden": {"tomatoes", "garden", "grow", "vegetables", "plants"},
    "music": {"piano", "music", "play", "song", "sing"},
    "water": {"sea", "fishing", "boat", "harbor", "ocean"},
}


class FakeEmbedder:
    model_id = "fake:concepts-v1"

    def __init__(self, fail=False):
        self.fail = fail
        self.documents = []

    @staticmethod
    def vector(text):
        words = set(text.casefold().replace("?", " ").replace(".", " ").split())
        return [1.0 if words & vocabulary else 0.0 for vocabulary in CONCEPTS.values()] + [0.05]

    def embed_documents(self, texts):
        if self.fail:
            return None
        self.documents.extend(texts)
        return [self.vector(text) for text in texts]

    def embed_query(self, text):
        return None if self.fail else self.vector(text)

    def close(self):
        pass


class SemanticRecallTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"DEMO_ASR_PATH": "", "PIPER_VOICE_PATH": ""}))
        self.store = temporary_store()
        self.addCleanup(self.store.drop)
        self.app = create_app(DemoProvider(), self.store)
        self.client = self.enterContext(
            TestClient(self.app, base_url="https://testserver", headers={"X-Companion-Request": "1"}))
        self.embedder = FakeEmbedder()
        self.app.state.note_retriever = NoteRetriever(self.embedder, EmbeddingSettings(provider="local"))

    def register(self, email="ada@example.test"):
        response = self.client.post("/api/household/register", json={
            "email": email, "password": PASSWORD, "preferred_name": "Ada", "timezone": "UTC",
            "setup_mode": "self", "consent": True,
        })
        self.assertEqual(response.status_code, 201, response.text)
        self.client.put(MEMORY, json={"enabled": True}).raise_for_status()

    def say(self, text):
        session = self.client.post("/api/companion/session").json()["session_id"]
        response = self.client.post("/api/companion/turn", files={"session_id": (None, session), "text": (None, text)})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["reply"]

    def stored(self):
        with self.store.transaction() as db:
            return {row["content"]: row for row in db.personal_memories.find({})}

    def test_paraphrase_is_recalled_and_vectors_are_stored_per_version(self):
        self.register()
        self.say("Remember that my first car was a blue Beetle")
        self.say("I love growing tomatoes")
        self.assertEqual(self.say("What did I drive when I was young?"),
                         "You told me: “my first car was a blue Beetle”.")
        rows = self.stored()
        beetle = rows["my first car was a blue Beetle"]
        self.assertEqual(beetle["embedding_model"], "fake:concepts-v1")
        self.assertEqual(beetle["embedding_version"], beetle["version"])
        # Review never exposes vectors.
        notes = self.client.get(MEMORY).json()["notes"]
        self.assertTrue(notes)
        self.assertTrue(all("embedding" not in note for note in notes))
        # Unrelated questions still get "not sure", never a guess.
        self.assertTrue(self.say("What is the capital of France?").startswith("I’m not sure"))

    def test_editing_clears_the_old_vector_and_deleting_removes_the_note(self):
        self.register()
        self.say("Remember that my first car was a blue Beetle")
        self.say("What did I drive when I was young?")
        note = self.client.get(MEMORY).json()["notes"][0]
        self.client.patch(f"{MEMORY}/{note['id']}", json={"content": "I played the piano at church", "version": note["version"]}).raise_for_status()
        edited = self.stored()["I played the piano at church"]
        self.assertNotIn("embedding", edited)
        self.assertTrue(self.say("What did I drive when I was young?").startswith("I’m not sure"))
        self.assertEqual(self.say("What music did I make?"), "You told me: “I played the piano at church”.")

        self.client.delete(f"{MEMORY}/{note['id']}").raise_for_status()
        self.assertEqual(self.stored(), {})
        self.assertTrue(self.say("What music did I make?").startswith("I’m not sure"))

    def test_recall_never_crosses_households(self):
        self.register("first@example.test")
        self.say("Remember that my first car was a blue Beetle")
        self.client.cookies.clear()
        self.register("second@example.test")
        self.say("Remember that we kept a boat in the harbor")
        self.assertTrue(self.say("What did I drive when I was young?").startswith("I’m not sure"))
        self.assertNotIn("my first car was a blue Beetle", self.embedder.documents[1:])

    def test_memory_off_and_embedding_failure(self):
        self.register()
        self.say("Remember that my first car was a blue Beetle")
        self.client.put(MEMORY, json={"enabled": False}).raise_for_status()
        sent_before = len(self.embedder.documents)
        self.assertTrue(self.say("What did I drive when I was young?").startswith("I’m not sure"))
        self.assertEqual(len(self.embedder.documents), sent_before)

        self.client.put(MEMORY, json={"enabled": True}).raise_for_status()
        self.embedder.fail = True
        # With no vectors the keyword recall still answers keyword questions.
        self.assertEqual(self.say("What was my first car?"), "You told me: “my first car was a blue Beetle”.")

    def test_atlas_uses_versioned_candidates_and_ignores_stale_or_foreign_hits(self):
        self.register()
        retriever = AtlasNoteRetriever(EmbeddingSettings(provider="atlas", semantic_weight=0.8))
        retriever.status = "ready"
        self.app.state.note_retriever = retriever
        self.say("Remember that my first car was a blue Beetle")
        primary = self.client.get("/api/household/state").json()["household_id"]
        old_id = None

        def search(pipeline):
            nonlocal old_id
            options = pipeline[0]["$vectorSearch"]
            self.assertEqual(options["filter"], {"household_id": {"$eq": primary}})
            self.assertEqual(options["path"], "content")
            self.assertIn("text", options["query"])
            if old_id is None:
                with self.store.transaction() as db:
                    old_id = db.memory_search_documents.find_one({"household_id": primary})["publication_id"]
            return [{"_id": "different-household-publication", "score": 1}, {"_id": old_id, "score": 0.99}]

        fields = index_model("daylily_memory_v1").document["definition"]["fields"]
        self.assertEqual(fields[0]["type"], "autoEmbed")
        self.assertIn({"type": "filter", "path": "household_id"}, fields)
        with patch.object(self.store, "search_memory", side_effect=search):
            self.assertIn("blue Beetle", self.say("What did I drive as a teenager?"))
            note = self.client.get(MEMORY).json()["notes"][0]
            self.client.patch(f"{MEMORY}/{note['id']}", json={
                "content": "I played the piano at church", "version": note["version"],
            }).raise_for_status()
            self.assertTrue(self.say("What did I drive as a teenager?").startswith("I’m not sure"))
            self.client.put(MEMORY, json={"enabled": False}).raise_for_status()
            with self.store.transaction() as db:
                self.assertEqual(db.memory_search_documents.count_documents({"household_id": primary}), 0)
            self.client.put(MEMORY, json={"enabled": True}).raise_for_status()
            self.assertTrue(self.say("What did I drive as a teenager?").startswith("I’m not sure"))
            self.client.put("/api/household/consent", json={"consent": False}).raise_for_status()
            with self.store.transaction() as db:
                self.assertEqual(db.memory_search_documents.count_documents({"household_id": primary}), 0)


if __name__ == "__main__":
    unittest.main()
