"""Checks for the synthetic memory-recall fixture and scripts/eval_memory_recall.py. No network.

The hybrid tests use a hand-written concept embedder. They test the evaluation plumbing and the
hybrid code path, not real semantic quality: only a real provider run of the script measures that.
"""

import io
import json
import re
import tempfile
import unittest
from collections import defaultdict
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from gateway.memory_retrieval import choose, rank
from gateway.personal_memory import safe_note, topic_for
from gateway.settings import EmbeddingSettings, load_settings
from scripts import eval_memory_recall as recall

FIXTURE = recall.load_fixture()
HOUSEHOLDS = FIXTURE["households"]
QUERIES = FIXTURE["queries"]

# Measured keyword baseline on the full fixture when this test was written: answerable recall@3 =
# 41.5 of 94 relevant-source credit, decision accuracy = 67/120. Raise these when recall improves;
# never lower them to make a change pass.
KEYWORD_RECALL_AT_3 = 0.4414
KEYWORD_DECISION_ACCURACY = 0.5583
TOLERANCE = 0.01


class FixtureIntegrityTest(unittest.TestCase):
    def test_ids_are_unique(self):
        note_ids = [note["id"] for data in HOUSEHOLDS.values() for note in data["notes"]]
        self.assertEqual(len(note_ids), len(set(note_ids)))
        query_ids = [q["id"] for q in QUERIES]
        self.assertEqual(len(query_ids), len(set(query_ids)))
        pairs = [(q["household"], q["query"].casefold()) for q in QUERIES]
        self.assertEqual(len(pairs), len(set(pairs)))

    def test_relevant_ids_belong_to_the_querys_own_household(self):
        for q in QUERIES:
            own = {note["id"] for note in HOUSEHOLDS[q["household"]]["notes"]}
            self.assertTrue(set(q["relevant"]) <= own, q["id"])

    def test_expectations_and_categories_are_consistent(self):
        for q in QUERIES:
            self.assertIn(q["category"], recall.CATEGORIES, q["id"])
            self.assertIn(q["expect"], recall.EXPECTS, q["id"])
            self.assertIsInstance(q["held_out"], bool, q["id"])
            count = {"single": 1, "none": 0}.get(q["expect"])
            if count is None:
                self.assertGreaterEqual(len(q["relevant"]), 2, q["id"])
            else:
                self.assertEqual(len(q["relevant"]), count, q["id"])
            if q["category"] in ("unanswerable", "filler"):
                self.assertEqual(q["expect"], "none", q["id"])
            if q["category"] == "contradiction":
                self.assertEqual(q["expect"], "ambiguous", q["id"])

    def test_notes_are_ones_the_companion_would_actually_store(self):
        for household, data in HOUSEHOLDS.items():
            notes = data["notes"]
            self.assertTrue(8 <= len(notes) <= 20, household)
            for note in notes:
                self.assertTrue(safe_note(note["content"]), note["id"])
            # Notes sharing a topic overwrite each other in the store, so contradictions must differ in topic.
            topics = [topic_for(note["content"]) for note in notes]
            self.assertEqual(len(topics), len(set(topics)), household)

    def test_every_category_has_tune_and_held_out_queries(self):
        for category in recall.CATEGORIES:
            flags = [q["held_out"] for q in QUERIES if q["category"] == category]
            self.assertIn(True, flags, category)
            self.assertIn(False, flags, category)
        share = sum(q["held_out"] for q in QUERIES) / len(QUERIES)
        self.assertTrue(0.3 <= share <= 0.5, share)

    def test_similar_names_recur_across_households(self):
        households_with = defaultdict(set)
        for household, data in HOUSEHOLDS.items():
            for note in data["notes"]:
                for name in re.findall(r"\b[A-Z][a-z]+\b", note["content"]):
                    households_with[name].add(household)
        self.assertGreaterEqual(len(households_with["Maya"]), 3)
        cross = [q for q in QUERIES if q["category"] == "cross_household"]
        self.assertTrue(any(q["expect"] == "none" for q in cross))
        self.assertTrue(any(q["expect"] == "single" for q in cross))

    def test_repeated_questions_share_their_answer(self):
        groups = defaultdict(list)
        for q in QUERIES:
            if "intent" in q:
                groups[q["intent"]].append(q)
        self.assertTrue(groups)
        for intent, members in groups.items():
            self.assertGreaterEqual(len(members), 2, intent)
            self.assertEqual(len({(m["household"], tuple(m["relevant"])) for m in members}), 1, intent)
        self.assertTrue(any(q["category"] == "repeat" and "intent" in q for q in QUERIES))


class KeywordBaselineTest(unittest.TestCase):
    """Current behaviour without vectors. A regression floor, not a quality bar."""

    @classmethod
    def setUpClass(cls):
        cls.results = recall.run(FIXTURE, settings=EmbeddingSettings())
        cls.summary = recall.summarize(cls.results)

    def test_never_answers_a_question_that_has_no_supported_note(self):
        unanswerable = [r for r in self.results if r.expect == "none"]
        self.assertTrue(unanswerable)
        self.assertEqual([r.id for r in unanswerable if r.chosen], [])

    def test_recall_and_decisions_do_not_regress(self):
        overall = self.summary["overall"]
        self.assertGreaterEqual(overall["recall@3"], KEYWORD_RECALL_AT_3 - TOLERANCE)
        self.assertGreaterEqual(overall["decision_accuracy"], KEYWORD_DECISION_ACCURACY - TOLERANCE)

    def test_only_the_households_own_notes_are_ranked(self):
        for r in self.results:
            own = {note["id"] for note in HOUSEHOLDS[r.household]["notes"]}
            self.assertTrue(set(r.ranked) <= own and set(r.chosen) <= own, r.id)


# --- plumbing-only fake embedder -------------------------------------------------------------------
# Each concept is one dimension; a text's vector marks the concepts its words map to. It is written
# for the h-rose household only. Passing these tests shows the hybrid path and the metrics are wired
# correctly; it is not evidence that any real embedding model handles paraphrases.
CONCEPTS = {
    "car": ("car", "drive", "drove", "beetle"),
    "hometown": ("childhood", "village", "grew", "grow", "raised"),
    "baking": ("baked", "bread", "make"),
    "mother": ("mother", "mum"),
    "granddaughter": ("granddaughter", "maya"),
    "occupation": ("job", "work", "worked", "living", "nurse", "librarian", "nets"),
    "wedding": ("married",),
    "dance": ("dancing", "foxtrot"),
    "flower": ("flower", "flowers"),
    "honeymoon": ("honeymoon",),
    "cat": ("cat",),
    "father": ("father", "dad"),
    "choir": ("choir", "sang"),
    "friend": ("friend",),
}
WORD_CONCEPT = {word: concept for concept, words in CONCEPTS.items() for word in words}
DIMENSIONS = sorted(CONCEPTS)


class ConceptEmbedder:
    model_id = "fake:concepts"

    def __init__(self, fail_queries=(), fail_documents=False):
        self.fail_queries = set(fail_queries)
        self.fail_documents = fail_documents
        self.document_calls = 0
        self.closed = False

    @staticmethod
    def vector(text):
        concepts = {WORD_CONCEPT.get(word) for word in re.findall(r"[a-z]+", text.lower())}
        return [1.0 if dimension in concepts else 0.0 for dimension in DIMENSIONS]

    def embed_documents(self, texts):
        self.document_calls += 1
        return None if self.fail_documents else [self.vector(text) for text in texts]

    def embed_query(self, text):
        return None if text in self.fail_queries else self.vector(text)

    def close(self):
        self.closed = True


ROSE = [q for q in QUERIES if q["household"] == "h-rose"]
# "What colour was Arthur's car?" is a hard negative: concept overlap alone cannot tell the person's
# car from someone else's, so this fake embedder answers it. Real providers must be measured on it.
HARD_NEGATIVES = {"What colour was Arthur's car?"}


class HybridPlumbingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.embedder = ConceptEmbedder()
        cls.vectors = recall.embed_fixture(FIXTURE, cls.embedder, queries=ROSE)
        cls.settings = EmbeddingSettings()
        cls.hybrid = {r.id: r for r in recall.run(FIXTURE, settings=cls.settings, vectors=cls.vectors, queries=ROSE)}
        cls.keyword = {r.id: r for r in recall.run(FIXTURE, settings=cls.settings, queries=ROSE)}

    def test_documents_are_embedded_once_per_household(self):
        self.assertEqual(self.embedder.document_calls, len(HOUSEHOLDS))
        self.assertEqual(set(self.vectors.notes["h-rose"]), {n["id"] for n in HOUSEHOLDS["h-rose"]["notes"]})

    def test_hybrid_answers_paraphrases_that_keyword_recall_misses(self):
        paraphrases = [q["id"] for q in ROSE if q["category"] == "paraphrase"]
        self.assertTrue(paraphrases)
        for query_id in paraphrases:
            self.assertTrue(recall.is_correct(self.hybrid[query_id]), self.hybrid[query_id])
            self.assertFalse(self.keyword[query_id].chosen, query_id)
        hybrid = recall.metrics([self.hybrid[i] for i in paraphrases])
        self.assertEqual(hybrid["recall@1"], 1.0)

    def test_hybrid_still_abstains_without_support(self):
        for q in ROSE:
            if q["expect"] == "none" and q["query"] not in HARD_NEGATIVES:
                self.assertEqual(self.hybrid[q["id"]].chosen, (), q["query"])

    def test_conflicting_notes_stay_ambiguous(self):
        honeymoon = next(q["id"] for q in ROSE if q["query"] == "Where was our honeymoon?")
        self.assertEqual(set(self.hybrid[honeymoon].chosen), {"rose-09", "rose-10"})
        self.assertFalse(recall.is_false_confident(self.hybrid[honeymoon]))

    def test_decide_matches_choose_for_every_swept_setting(self):
        grid = {"semantic_weight": (0.4, 0.6, 1.0), "min_score": (0.2, 0.5, 0.7), "margin": (0.02, 0.15)}
        for weight in grid["semantic_weight"]:
            for min_score in grid["min_score"]:
                for margin in grid["margin"]:
                    settings = replace(self.settings, semantic_weight=weight, min_score=min_score, margin=margin)
                    for q in ROSE:
                        notes = HOUSEHOLDS["h-rose"]["notes"]
                        kwargs = dict(settings=settings, query_vector=self.vectors.queries[q["id"]],
                                      note_vectors=self.vectors.notes["h-rose"])
                        expected = [n["id"] for n in choose(q["query"], notes, **kwargs)]
                        got = [n["id"] for n in recall.decide(rank(q["query"], notes, **kwargs), settings)]
                        self.assertEqual(got, expected, (q["query"], settings))

    def test_a_failed_query_embedding_falls_back_to_keyword_recall(self):
        text = "What car did I have?"
        embedder = ConceptEmbedder(fail_queries={text})
        vectors = recall.embed_fixture(FIXTURE, embedder, queries=ROSE)
        results = {r.query: r for r in recall.run(FIXTURE, settings=self.settings, vectors=vectors, queries=ROSE)}
        self.assertTrue(results[text].keyword_fallback)
        self.assertEqual(results[text].chosen, ("rose-02",))
        self.assertEqual(recall.metrics(list(results.values()))["keyword_fallbacks"], 1)

    def test_failed_document_embedding_reports_nothing(self):
        self.assertIsNone(recall.embed_fixture(FIXTURE, ConceptEmbedder(fail_documents=True), queries=ROSE))

    def test_sweep_tunes_on_the_tune_split_and_reports_held_out(self):
        vectors = recall.embed_fixture(FIXTURE, ConceptEmbedder())
        grid = {"semantic_weight": (0.6, 0.8), "min_score": (0.4, 0.5), "margin": (0.08,)}
        tuned = recall.sweep(FIXTURE, vectors, self.settings, grid)
        self.assertEqual(tuned["tune"]["n"], sum(not q["held_out"] for q in QUERIES))
        self.assertEqual(tuned["held_out"]["overall"]["n"], sum(q["held_out"] for q in QUERIES))
        self.assertIn(tuned["settings"]["semantic_weight"], grid["semantic_weight"])


class CommandLineTest(unittest.TestCase):
    def test_keyword_report_states_its_scope_and_writes_json(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.json"
            lines = []
            report = recall.main(["--mode", "keyword", "--json", str(path)], out=lines.append)
            text = "\n".join(lines)
            self.assertIn("not response-quality metrics", text)
            self.assertIn("human reviewers", text)
            self.assertIn("recall@3 >= 90%", text)
            saved = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(saved["modes"]["keyword"]["summary"]["overall"]["n"], len(QUERIES))
        self.assertNotIn("hybrid", report["modes"])

    def test_hybrid_without_a_provider_is_skipped_not_scored(self):
        lines = []
        with patch.object(recall, "load_settings", lambda: load_settings({"EMBEDDINGS_PROVIDER": "none"})):
            report = recall.main(["--mode", "hybrid", "--sweep"], out=lines.append)
        self.assertNotIn("hybrid", report["modes"])
        self.assertIn("EMBEDDINGS_PROVIDER", "\n".join(lines))
        self.assertIn("VOYAGE_API_KEY", "\n".join(lines))

    def test_hybrid_with_an_embedder_reports_scores_and_closes_it(self):
        embedder = ConceptEmbedder()
        settings = replace(EmbeddingSettings(), provider="local")
        lines = []
        with patch.object(recall, "_hybrid_embedder", lambda out: (embedder, settings)):
            report = recall.main(["--mode", "hybrid", "--split", "held_out"], out=lines.append)
        self.assertEqual(report["modes"]["hybrid"]["model"], "fake:concepts")
        self.assertEqual(report["modes"]["hybrid"]["summary"]["overall"]["n"], sum(q["held_out"] for q in QUERIES))
        self.assertTrue(embedder.closed)

    def test_default_run_prints_without_error(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer), patch.object(recall, "_hybrid_embedder", lambda out: None):
            recall.main(["--mode", "both", "--split", "tune"])
        self.assertIn("== keyword", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
