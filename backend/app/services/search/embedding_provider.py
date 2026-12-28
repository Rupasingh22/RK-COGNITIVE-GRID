import asyncio
import hashlib
import math
from typing import Sequence

from app.core.config import Settings
from app.infrastructure.ai.interfaces import EmbeddingProvider
from app.services.search.normalizer import tokenize_query


class EmbeddingProviderError(Exception):
    """Raised when an embedding provider fails, times out, or returns invalid vectors."""


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 0.0:
        return vec
    return [v / norm for v in vec]


def validate_vectors(vectors: Sequence[Sequence[float]], *, expected_dims: int, expected_count: int) -> list[list[float]]:
    if len(vectors) != expected_count:
        raise EmbeddingProviderError(
            f"Provider returned {len(vectors)} vectors; expected {expected_count}."
        )
    validated: list[list[float]] = []
    for vec in vectors:
        if len(vec) != expected_dims:
            raise EmbeddingProviderError(
                f"Embedding dimension mismatch: expected {expected_dims}, got {len(vec)}."
            )
        floats = [float(x) for x in vec]
        if any(math.isnan(x) or math.isinf(x) for x in floats):
            raise EmbeddingProviderError("Embedding contains NaN or infinite values.")
        validated.append(floats)
    return validated


class LocalHashingEmbeddingProvider(EmbeddingProvider):
    """Deterministic, offline, zero-download L2-normalized feature-hashing embeddings.

    Uses signed BLAKE2b hashing of unigrams & bigrams. Never produces random vectors
    and requires no external API keys or model downloads.
    """

    def __init__(
        self,
        *,
        model_name: str = "rk-local-hash-v1",
        dimensions: int = 384,
        version: str = "1.0.0",
    ) -> None:
        self.model_name = model_name
        self.dimensions = max(32, int(dimensions))
        self.version = version

    def _embed_one(self, text: str) -> list[float]:
        tokens = tokenize_query(text, drop_stopwords=True)
        features: list[str] = list(tokens)
        # Add adjacent bigrams for light phrase sensitivity
        for i in range(len(tokens) - 1):
            features.append(f"{tokens[i]}_{tokens[i + 1]}")

        vec = [0.0] * self.dimensions
        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            # Sublinear TF weight
            vec[idx] += sign
        return _l2_normalize(vec)

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        cleaned = [(t or "").strip() for t in texts]
        if any(not t for t in cleaned):
            raise EmbeddingProviderError("Cannot generate embeddings for empty text input.")
        vectors = [self._embed_one(t) for t in cleaned]
        return validate_vectors(vectors, expected_dims=self.dimensions, expected_count=len(cleaned))


class SentenceTransformerEmbeddingProvider(EmbeddingProvider):
    """Optional local SentenceTransformer adapter (loads lazily on first call)."""

    def __init__(
        self,
        *,
        model_name: str = "all-MiniLM-L6-v2",
        dimensions: int = 384,
        version: str = "1.0.0",
    ) -> None:
        self.model_name = model_name
        self.dimensions = dimensions
        self.version = version
        self._model = None

    def _load(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        cleaned = [(t or "").strip() for t in texts]
        if any(not t for t in cleaned):
            raise EmbeddingProviderError("Cannot generate embeddings for empty text input.")
        try:
            model = self._load()
            arr = await asyncio.to_thread(model.encode, cleaned, normalize_embeddings=True)
            vectors = [list(map(float, row)) for row in arr]
        except Exception as exc:
            raise EmbeddingProviderError(f"SentenceTransformer failure: {type(exc).__name__}") from exc
        return validate_vectors(vectors, expected_dims=self.dimensions, expected_count=len(cleaned))


class DisabledEmbeddingProvider(EmbeddingProvider):
    """Explicit provider used when embeddings are disabled."""

    model_name = "none"
    dimensions = 0
    version = "0.0.0"

    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        raise EmbeddingProviderError("Embedding provider is disabled (embedding_provider=none).")


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Instantiate the configured EmbeddingProvider without silent fake fallbacks."""
    provider_key = (settings.embedding_provider or "local_hash").strip().lower()
    if provider_key == "local_hash":
        return LocalHashingEmbeddingProvider(
            model_name=settings.embedding_model_name,
            dimensions=settings.embedding_dimensions,
            version=settings.embedding_version,
        )
    if provider_key == "sentence_transformers":
        return SentenceTransformerEmbeddingProvider(
            model_name=settings.embedding_model_name,
            dimensions=settings.embedding_dimensions,
            version=settings.embedding_version,
        )
    if provider_key == "none":
        return DisabledEmbeddingProvider()
    raise EmbeddingProviderError(f"Unsupported embedding provider '{provider_key}'.")


def get_provider_metadata(provider: EmbeddingProvider) -> dict[str, object]:
    return {
        "model_name": getattr(provider, "model_name", "unknown"),
        "dimensions": int(getattr(provider, "dimensions", 0)),
        "version": getattr(provider, "version", "1.0.0"),
        "provider_class": type(provider).__name__,
    }
