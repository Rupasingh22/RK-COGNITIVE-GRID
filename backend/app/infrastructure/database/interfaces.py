from abc import ABC, abstractmethod
from typing import Any, Mapping, Sequence


class DatabaseConnection(ABC):
    """Abstract lifecycle and health interface for relational databases (e.g., PostgreSQL)."""

    @abstractmethod
    async def connect(self) -> None:
        """Open connection pool."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Close connection pool cleanly."""

    @abstractmethod
    async def ping(self) -> bool:
        """Return True if database is reachable."""


class GraphStore(ABC):
    """Abstract interface for knowledge graph stores (e.g., Neo4j)."""

    @abstractmethod
    async def execute_read(self, query: str, params: Mapping[str, Any] | None = None) -> Sequence[dict[str, Any]]:
        """Execute a read-only graph query."""

    @abstractmethod
    async def ping(self) -> bool:
        """Return True if graph store is reachable."""


class CacheStore(ABC):
    """Abstract interface for cache and ephemeral state stores (e.g., Redis)."""

    @abstractmethod
    async def get(self, key: str) -> str | None:
        """Retrieve cached string value."""

    @abstractmethod
    async def set(self, key: str, value: str, *, ttl_seconds: int | None = None) -> None:
        """Store string value with optional TTL."""

    @abstractmethod
    async def ping(self) -> bool:
        """Return True if cache store is reachable."""


class VectorStore(ABC):
    """Abstract interface for vector similarity stores (e.g., pgvector)."""

    @abstractmethod
    async def ping(self) -> bool:
        """Return True if vector store is reachable."""
