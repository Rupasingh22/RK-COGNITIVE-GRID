from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class RetrievedChunk:
    """Contract for a retrieved knowledge fragment."""

    document_id: str
    content: str
    score: float
    metadata: dict[str, Any]


class EmbeddingProvider(ABC):
    """Abstract interface for text embedding providers."""

    @abstractmethod
    async def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        """Generate vector embeddings for a sequence of texts."""


class LLMProvider(ABC):
    """Abstract interface for large language model inference providers."""

    @abstractmethod
    async def generate(self, prompt: str, *, system_prompt: str | None = None) -> str:
        """Generate a text completion for the given prompt."""


class KnowledgeRetriever(ABC):
    """Abstract interface for hybrid semantic/graph knowledge retrieval."""

    @abstractmethod
    async def retrieve(self, query: str, *, top_k: int = 5) -> Sequence[RetrievedChunk]:
        """Retrieve relevant knowledge chunks for a query."""
