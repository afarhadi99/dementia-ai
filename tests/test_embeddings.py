"""Embedders: the Voyage contract via httpx.MockTransport, the local provider via a stand-in
fastembed module. No network and no model downloads."""

import json
import logging
import sys
import threading
import types
import unittest
from unittest.mock import patch

import httpx
import numpy as np

from gateway import embeddings
from gateway.embeddings import (
    MAX_BATCH_SIZE, MAX_TEXT_CHARS, LocalEmbedder, VoyageEmbedder, create_embedder,
)
from gateway.settings import EmbeddingSettings

KEY = "synthetic-test-key"
NOTE = "My daughter Mira visits on Sundays."


def voyage_settings(**overrides) -> EmbeddingSettings:
    values = dict(provider="voyage", voyage_api_key=KEY, voyage_model="voyage-3.5-lite",
                  voyage_base_url="https://voyage.example.test")
    values.update(overrides)
    return EmbeddingSettings(**values)


def fake_vector(text: str, dim: int = 4) -> list[float]:
    return [float(len(text)), 1.0] + [0.5] * (dim - 2)


def ok_response(request: httpx.Request, *, reverse: bool = False) -> httpx.Response:
    inputs = json.loads(request.content)["input"]
    data = [{"object": "embedding", "embedding": fake_vector(text), "index": i}
            for i, text in enumerate(inputs)]
    if reverse:
        data.reverse()
    return httpx.Response(200, json={"object": "list", "data": data, "model": "voyage-3.5-lite",
                                     "usage": {"total_tokens": 8}})


class VoyageHarness:
    def __init__(self, handler=None):
        self.requests: list[httpx.Request] = []
        self._handler = handler or ok_response

        def record(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return self._handler(request)

        self.client = httpx.Client(transport=httpx.MockTransport(record), follow_redirects=True)

    def embedder(self, **overrides) -> VoyageEmbedder:
        return VoyageEmbedder(voyage_settings(**overrides), client=self.client)

    def bodies(self) -> list[dict]:
        return [json.loads(request.content) for request in self.requests]


class VoyageContractTests(unittest.TestCase):
    def test_documents_request_shape(self):
        harness = VoyageHarness()
        embedder = harness.embedder()
        vectors = embedder.embed_documents([NOTE, "  I like tulips.  "])
        self.assertEqual(vectors, [fake_vector(NOTE), fake_vector("I like tulips.")])
        self.assertTrue(all(type(value) is float for vector in vectors for value in vector))
        request = harness.requests[0]
        self.assertEqual(str(request.url), "https://voyage.example.test/v1/embeddings")
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.headers["authorization"], f"Bearer {KEY}")
        self.assertEqual(harness.bodies()[0], {"input": [NOTE, "I like tulips."],
                                               "model": "voyage-3.5-lite", "input_type": "document"})
        self.assertEqual(embedder.model_id, "voyage:voyage-3.5-lite")

    def test_query_uses_query_input_type(self):
        harness = VoyageHarness()
        vector = harness.embedder().embed_query("When does Mira visit?")
        self.assertEqual(vector, fake_vector("When does Mira visit?"))
        self.assertEqual(harness.bodies()[0]["input_type"], "query")
        self.assertEqual(harness.bodies()[0]["input"], ["When does Mira visit?"])

    def test_batches_beyond_the_batch_size_keep_order(self):
        harness = VoyageHarness()
        texts = [f"note{'x' * i}" for i in range(MAX_BATCH_SIZE * 2 + 5)]
        vectors = harness.embedder().embed_documents(texts)
        self.assertEqual([len(body["input"]) for body in harness.bodies()],
                         [MAX_BATCH_SIZE, MAX_BATCH_SIZE, 5])
        self.assertEqual(vectors, [fake_vector(text) for text in texts])

    def test_reorders_by_index(self):
        harness = VoyageHarness(lambda request: ok_response(request, reverse=True))
        texts = ["a", "bb", "ccc"]
        self.assertEqual(harness.embedder().embed_documents(texts), [fake_vector(t) for t in texts])

    def test_caps_input_length(self):
        harness = VoyageHarness()
        harness.embedder().embed_query("y" * (MAX_TEXT_CHARS * 3))
        self.assertEqual(len(harness.bodies()[0]["input"][0]), MAX_TEXT_CHARS)

    def test_empty_list_makes_no_request(self):
        harness = VoyageHarness()
        self.assertEqual(harness.embedder().embed_documents([]), [])
        self.assertEqual(harness.requests, [])

    def test_create_embedder_builds_voyage_with_model_id(self):
        embedder = create_embedder(voyage_settings(voyage_model="voyage-4-lite"))
        try:
            self.assertIsInstance(embedder, VoyageEmbedder)
            self.assertEqual(embedder.model_id, "voyage:voyage-4-lite")
        finally:
            embedder.close()


class VoyageFailureTests(unittest.TestCase):
    def assert_fails(self, handler, *, texts=None, query=True):
        harness = VoyageHarness(handler)
        embedder = harness.embedder()
        with self.assertLogs("gateway.embeddings", logging.WARNING) as logs:
            self.assertIsNone(embedder.embed_documents(texts or [NOTE, "I like tulips."]))
            if query:
                self.assertIsNone(embedder.embed_query("When does Mira visit?"))
        joined = "\n".join(logs.output)
        for secret in (KEY, NOTE, "Mira", "tulips"):
            self.assertNotIn(secret, joined)
        return harness, joined

    def test_client_error(self):
        _, logged = self.assert_fails(lambda r: httpx.Response(401, json={"detail": "bad key"}))
        self.assertIn("HTTP 401", logged)

    def test_server_error(self):
        _, logged = self.assert_fails(lambda r: httpx.Response(503, text="busy"))
        self.assertIn("HTTP 503", logged)

    def test_timeout(self):
        def timeout(request):
            raise httpx.ReadTimeout("timed out", request=request)

        _, logged = self.assert_fails(timeout)
        self.assertIn("ReadTimeout", logged)

    def test_redirect_is_not_followed(self):
        def redirect(request):
            if request.url.host == "elsewhere.example.test":
                return ok_response(request)
            return httpx.Response(307, headers={"location": "https://elsewhere.example.test/v1/embeddings"})

        harness, _ = self.assert_fails(redirect)
        self.assertEqual({request.url.host for request in harness.requests}, {"voyage.example.test"})

    def test_malformed_json(self):
        self.assert_fails(lambda r: httpx.Response(200, content=b"{not json"))

    def test_missing_data(self):
        self.assert_fails(lambda r: httpx.Response(200, json={"object": "list"}))

    def test_wrong_count(self):
        def short(request):
            return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2], "index": 0}]})

        self.assert_fails(short, texts=["a", "b"], query=False)

    def test_duplicate_index(self):
        def duplicate(request):
            count = len(json.loads(request.content)["input"])
            return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2], "index": 0}] * count})

        self.assert_fails(duplicate, texts=["a", "b"], query=False)

    def test_mixed_dimensions_within_a_batch(self):
        def mixed(request):
            count = len(json.loads(request.content)["input"])
            data = [{"embedding": [0.1] * (2 + i), "index": i} for i in range(count)]
            return httpx.Response(200, json={"data": data})

        self.assert_fails(mixed, texts=["a", "b"], query=False)

    def test_mixed_dimensions_across_batches(self):
        calls = []

        def growing(request):
            calls.append(1)
            count = len(json.loads(request.content)["input"])
            data = [{"embedding": [0.1] * (2 + len(calls)), "index": i} for i in range(count)]
            return httpx.Response(200, json={"data": data})

        harness = VoyageHarness(growing)
        with self.assertLogs("gateway.embeddings", logging.WARNING):
            self.assertIsNone(harness.embedder().embed_documents(["n"] * (MAX_BATCH_SIZE + 1)))
        self.assertEqual(len(harness.requests), 2)

    def test_non_finite_and_non_numeric_values(self):
        for bad in ("NaN", "Infinity", '"0.1"', "true", "null"):
            with self.subTest(value=bad):
                body = '{"data": [{"embedding": [0.1, %s], "index": 0}]}' % bad
                self.assert_fails(lambda r, body=body: httpx.Response(200, content=body.encode()),
                                  texts=["a"])

    def test_empty_vector(self):
        self.assert_fails(lambda r: httpx.Response(200, json={"data": [{"embedding": [], "index": 0}]}),
                          texts=["a"])

    def test_oversized_declared_response(self):
        with patch.object(embeddings, "MAX_RESPONSE_BYTES", 64):
            self.assert_fails(lambda r: ok_response(r))

    def test_oversized_streamed_response(self):
        def chunked(request):
            return httpx.Response(200, content=iter([b'{"data": [' + b" " * 40] * 4))

        with patch.object(embeddings, "MAX_RESPONSE_BYTES", 64):
            self.assert_fails(chunked)

    def test_empty_text_fails_without_a_request(self):
        harness = VoyageHarness()
        with self.assertLogs("gateway.embeddings", logging.WARNING):
            self.assertIsNone(harness.embedder().embed_documents([NOTE, "   "]))
            self.assertIsNone(harness.embedder().embed_query(""))
        self.assertEqual(harness.requests, [])


class CreateEmbedderTests(unittest.TestCase):
    def test_none_provider(self):
        self.assertIsNone(create_embedder(EmbeddingSettings()))

    def test_voyage_without_key(self):
        with self.assertLogs("gateway.embeddings", logging.WARNING):
            self.assertIsNone(create_embedder(voyage_settings(voyage_api_key="")))

    def test_local_provider_is_lazy(self):
        with patch.dict(sys.modules, {"fastembed": None}):
            embedder = create_embedder(EmbeddingSettings(provider="local"))
        self.assertIsInstance(embedder, LocalEmbedder)
        self.assertEqual(embedder.model_id, "local:BAAI/bge-small-en-v1.5")


class FakeTextEmbedding:
    instances: list["FakeTextEmbedding"] = []

    def __init__(self, model_name: str, **kwargs):
        self.model_name = model_name
        self.kwargs = kwargs
        self.calls: list[tuple[str, list[str]]] = []
        FakeTextEmbedding.instances.append(self)

    def embed(self, documents, batch_size: int = 256, **kwargs):
        documents = list(documents)
        self.calls.append(("embed", documents))
        for text in documents:
            yield np.array(fake_vector(text), dtype=np.float32)

    def query_embed(self, query, **kwargs):
        queries = [query] if isinstance(query, str) else list(query)
        self.calls.append(("query", queries))
        for text in queries:
            yield np.array(fake_vector(text, dim=4), dtype=np.float32)


class LocalEmbedderTests(unittest.TestCase):
    def setUp(self):
        FakeTextEmbedding.instances = []
        self.module = types.ModuleType("fastembed")
        self.module.TextEmbedding = FakeTextEmbedding

    def test_missing_package_returns_none_and_logs_once(self):
        embedder = LocalEmbedder(EmbeddingSettings(provider="local"))
        with patch.dict(sys.modules, {"fastembed": None}), \
                self.assertLogs("gateway.embeddings", logging.WARNING) as logs:
            self.assertIsNone(embedder.embed_documents([NOTE]))
            self.assertIsNone(embedder.embed_query("When does Mira visit?"))
            self.assertIsNone(embedder.embed_documents([NOTE]))
        unavailable = [line for line in logs.output if "unavailable" in line]
        self.assertEqual(len(unavailable), 1)
        self.assertIn("ModuleNotFoundError", unavailable[0])
        self.assertNotIn("Mira", "\n".join(logs.output))

    def test_uncached_model_returns_none(self):
        class Uncached:
            def __init__(self, **kwargs):
                raise ValueError("Could not load model from any source.")

        self.module.TextEmbedding = Uncached
        embedder = LocalEmbedder(EmbeddingSettings(provider="local"))
        with patch.dict(sys.modules, {"fastembed": self.module}), \
                self.assertLogs("gateway.embeddings", logging.WARNING) as logs:
            self.assertIsNone(embedder.embed_query("When does Mira visit?"))
        self.assertIn("ValueError", logs.output[0])

    def test_loads_cached_model_once_and_embeds(self):
        embedder = LocalEmbedder(EmbeddingSettings(provider="local", local_model="BAAI/bge-small-en-v1.5"))
        texts = [f"note {i}" for i in range(MAX_BATCH_SIZE + 3)]
        with patch.dict(sys.modules, {"fastembed": self.module}):
            threads = [threading.Thread(target=embedder.embed_query, args=("hello",)) for _ in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            vectors = embedder.embed_documents(texts)
            query = embedder.embed_query("  When does Mira visit?  ")
        self.assertEqual(len(FakeTextEmbedding.instances), 1)
        model = FakeTextEmbedding.instances[0]
        self.assertEqual(model.model_name, "BAAI/bge-small-en-v1.5")
        self.assertEqual(model.kwargs, {"local_files_only": True})
        self.assertEqual(vectors, [fake_vector(text) for text in texts])
        self.assertTrue(all(type(value) is float for vector in vectors for value in vector))
        self.assertEqual([len(docs) for kind, docs in model.calls if kind == "embed"], [MAX_BATCH_SIZE, 3])
        self.assertEqual(model.calls[-1], ("query", ["When does Mira visit?"]))
        self.assertEqual(query, fake_vector("When does Mira visit?"))

    def test_falls_back_to_embed_without_query_embed(self):
        class DocumentsOnly(FakeTextEmbedding):
            query_embed = None

        self.module.TextEmbedding = DocumentsOnly
        embedder = LocalEmbedder(EmbeddingSettings(provider="local"))
        with patch.dict(sys.modules, {"fastembed": self.module}):
            self.assertEqual(embedder.embed_query("hello"), fake_vector("hello"))

    def test_inference_error_returns_none(self):
        class Broken(FakeTextEmbedding):
            def embed(self, documents, **kwargs):
                raise RuntimeError("onnx failure")

        self.module.TextEmbedding = Broken
        embedder = LocalEmbedder(EmbeddingSettings(provider="local"))
        with patch.dict(sys.modules, {"fastembed": self.module}), \
                self.assertLogs("gateway.embeddings", logging.WARNING) as logs:
            self.assertIsNone(embedder.embed_documents([NOTE]))
        self.assertIn("RuntimeError", logs.output[0])

    def test_non_finite_local_vector_returns_none(self):
        class NaNModel(FakeTextEmbedding):
            def embed(self, documents, **kwargs):
                for _ in documents:
                    yield np.array([0.1, np.nan], dtype=np.float32)

        self.module.TextEmbedding = NaNModel
        embedder = LocalEmbedder(EmbeddingSettings(provider="local"))
        with patch.dict(sys.modules, {"fastembed": self.module}), \
                self.assertLogs("gateway.embeddings", logging.WARNING):
            self.assertIsNone(embedder.embed_documents([NOTE]))


if __name__ == "__main__":
    unittest.main()
