"""Text embeddings for meaning-based recall of the person's own notes.

Callers run these synchronous methods from worker threads, after they have selected the
authenticated household and checked that memory is permitted. Nothing here stores or logs note
text, questions or vectors: logs carry provider names, HTTP status codes and exception type names.
Every `embed_*` method returns None on any failure so recall falls back to keywords.

Sending notes to an external provider ("voyage") is a data-flow decision for the operator: review
consent and the provider's retention terms before enabling it (rag-engineer "Trust and evaluation
scope"). The "local" provider keeps text on this machine.

Providers come from `EmbeddingSettings`:
- "voyage": POST {base}/v1/embeddings, `Authorization: Bearer <key>`,
  JSON {"input": [...], "model": ..., "input_type": "document" | "query"}
  -> {"data": [{"embedding": [...], "index": i}, ...]}
- "local": optional `fastembed` package (gateway/requirements-local-embeddings.txt), imported on
  first use, loading only a model that is already cached: it never downloads weights at runtime.
"""

import json
import logging
import math
import threading
from collections.abc import Iterable, Sequence
from typing import Any, Protocol

import httpx

from .settings import EmbeddingSettings

logger = logging.getLogger(__name__)

MAX_BATCH_SIZE = 64
MAX_TEXT_CHARS = 1_000
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_DIMENSION = 8_192


class Embedder(Protocol):
    model_id: str

    def embed_documents(self, texts: list[str]) -> list[list[float]] | None: ...

    def embed_query(self, text: str) -> list[float] | None: ...

    def close(self) -> None: ...


class _ProviderFailure(Exception):
    """Unusable provider output. Its message is fixed text or a status code, never content."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _describe(error: BaseException) -> str:
    return str(error) if isinstance(error, _ProviderFailure) else type(error).__name__


def _prepare(texts: Sequence[str]) -> list[str]:
    """Stripped texts capped at MAX_TEXT_CHARS. An empty or non-text input fails the call."""
    prepared = []
    for text in texts:
        if not isinstance(text, str):
            raise _ProviderFailure("input is not text")
        text = text.strip()
        if not text:
            raise _ProviderFailure("empty input")
        prepared.append(text[:MAX_TEXT_CHARS])
    return prepared


def _batches(texts: list[str]) -> Iterable[list[str]]:
    for start in range(0, len(texts), MAX_BATCH_SIZE):
        yield texts[start:start + MAX_BATCH_SIZE]


def _vector(raw: Any) -> list[float]:
    """A plain list of finite floats from a JSON list or a numpy array."""
    if hasattr(raw, "tolist") and not isinstance(raw, list):
        raw = raw.tolist()
    if not isinstance(raw, list) or not raw or len(raw) > MAX_DIMENSION:
        raise _ProviderFailure("malformed vector")
    vector = []
    for value in raw:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _ProviderFailure("malformed vector")
        value = float(value)
        if not math.isfinite(value):
            raise _ProviderFailure("non-finite vector")
        vector.append(value)
    return vector


def _check_dimensions(vectors: list[list[float]]) -> list[list[float]]:
    if len({len(vector) for vector in vectors}) > 1:
        raise _ProviderFailure("mixed vector dimensions")
    return vectors


class VoyageEmbedder:
    """Voyage AI embeddings over a synchronous HTTP client. Redirects are never followed."""

    def __init__(self, settings: EmbeddingSettings, client: httpx.Client | None = None):
        self.model_id = settings.model_id or f"voyage:{settings.voyage_model}"
        self._model = settings.voyage_model
        self._key = settings.voyage_api_key
        self._url = f"{settings.voyage_base_url.rstrip('/')}/v1/embeddings"
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=settings.timeout_seconds, trust_env=False, follow_redirects=False
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]] | None:
        try:
            prepared = _prepare(texts)
            vectors: list[list[float]] = []
            for batch in _batches(prepared):
                vectors.extend(self._embed(batch, "document"))
            return _check_dimensions(vectors)
        except Exception as error:  # noqa: BLE001 - recall falls back to keywords.
            logger.warning("Voyage document embedding failed (%s)", _describe(error))
            return None

    def embed_query(self, text: str) -> list[float] | None:
        try:
            return self._embed(_prepare([text]), "query")[0]
        except Exception as error:  # noqa: BLE001 - recall falls back to keywords.
            logger.warning("Voyage query embedding failed (%s)", _describe(error))
            return None

    def _embed(self, batch: list[str], input_type: str) -> list[list[float]]:
        body = self._post({"input": batch, "model": self._model, "input_type": input_type})
        result = json.loads(body)
        data = result.get("data") if isinstance(result, dict) else None
        if not isinstance(data, list) or len(data) != len(batch):
            raise _ProviderFailure("unexpected embedding count")
        ordered: list[list[float] | None] = [None] * len(batch)
        for item in data:
            index = item.get("index") if isinstance(item, dict) else None
            if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(batch):
                raise _ProviderFailure("malformed embedding index")
            if ordered[index] is not None:
                raise _ProviderFailure("duplicate embedding index")
            ordered[index] = _vector(item.get("embedding"))
        return _check_dimensions(ordered)  # type: ignore[arg-type] - every slot is filled above.

    def _post(self, payload: dict) -> bytes:
        headers = {"authorization": f"Bearer {self._key}", "accept": "application/json"}
        # Redirects are refused per request too, so the key only reaches the configured host.
        with self._client.stream(
            "POST", self._url, headers=headers, json=payload, follow_redirects=False
        ) as response:
            if not response.is_success:
                raise _ProviderFailure(f"HTTP {response.status_code}", response.status_code)
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_RESPONSE_BYTES:
                raise _ProviderFailure("response too large")
            body = bytearray()
            for chunk in response.iter_bytes():
                if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                    raise _ProviderFailure("response too large")
                body.extend(chunk)
        return bytes(body)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()


class LocalEmbedder:
    """fastembed on this machine. Unavailable (None from every call) when the package or the
    cached model is missing; the reason is logged once and the gateway keeps keyword recall."""

    def __init__(self, settings: EmbeddingSettings):
        self.model_id = settings.model_id or f"local:{settings.local_model}"
        self._model_name = settings.local_model
        self._model: Any = None
        self._unavailable = False
        self._load_lock = threading.Lock()
        # One inference at a time keeps memory bounded on a small server.
        self._run_lock = threading.Lock()

    def _load(self) -> Any:
        if self._model is not None or self._unavailable:
            return self._model
        with self._load_lock:
            if self._model is None and not self._unavailable:
                try:
                    from fastembed import TextEmbedding

                    # local_files_only: never download weights at runtime; the operator pre-fetches.
                    self._model = TextEmbedding(model_name=self._model_name, local_files_only=True)
                except Exception as error:  # noqa: BLE001 - ImportError, missing cache, bad model.
                    self._unavailable = True
                    logger.warning("Local embeddings unavailable (%s); recall stays keyword-only",
                                   type(error).__name__)
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]] | None:
        try:
            prepared = _prepare(texts)
            if not prepared:
                return []
            model = self._load()
            if model is None:
                return None
            vectors: list[list[float]] = []
            with self._run_lock:
                for batch in _batches(prepared):
                    produced = [_vector(raw) for raw in model.embed(batch, batch_size=MAX_BATCH_SIZE)]
                    if len(produced) != len(batch):
                        raise _ProviderFailure("unexpected embedding count")
                    vectors.extend(produced)
            return _check_dimensions(vectors)
        except Exception as error:  # noqa: BLE001 - recall falls back to keywords.
            logger.warning("Local document embedding failed (%s)", _describe(error))
            return None

    def embed_query(self, text: str) -> list[float] | None:
        try:
            prepared = _prepare([text])
            model = self._load()
            if model is None:
                return None
            with self._run_lock:
                embed = getattr(model, "query_embed", None) or model.embed
                produced = [_vector(raw) for raw in embed(prepared)]
            if len(produced) != 1:
                raise _ProviderFailure("unexpected embedding count")
            return produced[0]
        except Exception as error:  # noqa: BLE001 - recall falls back to keywords.
            logger.warning("Local query embedding failed (%s)", _describe(error))
            return None

    def close(self) -> None:
        self._model = None


def create_embedder(settings: EmbeddingSettings) -> Embedder | None:
    """The configured embedder, or None when meaning-based recall is off."""
    if settings.provider in {"none", "atlas"}:
        return None
    if settings.provider == "voyage":
        if not settings.voyage_api_key:
            logger.warning("Voyage embeddings need an API key; recall stays keyword-only")
            return None
        return VoyageEmbedder(settings)
    if settings.provider == "local":
        return LocalEmbedder(settings)
    logger.warning("Unknown embeddings provider configured; recall stays keyword-only")
    return None
