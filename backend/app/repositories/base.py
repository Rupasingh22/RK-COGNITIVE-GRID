from abc import ABC, abstractmethod
from typing import Generic, Optional, Sequence, TypeVar

TEntity = TypeVar("TEntity")
TId = TypeVar("TId")


class BaseRepository(ABC, Generic[TEntity, TId]):
    """Abstract repository contract for domain persistence layers."""

    @abstractmethod
    async def get_by_id(self, entity_id: TId) -> Optional[TEntity]:
        """Fetch an entity by primary identifier."""

    @abstractmethod
    async def list_all(self, *, limit: int = 100, offset: int = 0) -> Sequence[TEntity]:
        """Return a paginated list of entities."""

    @abstractmethod
    async def add(self, entity: TEntity) -> TEntity:
        """Persist a new entity."""

    @abstractmethod
    async def delete(self, entity_id: TId) -> bool:
        """Delete an entity by identifier and return whether it existed."""
