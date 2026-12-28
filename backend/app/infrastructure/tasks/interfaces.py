from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class TaskDispatchResult:
    """Lightweight handle returned when enqueueing a background task."""

    task_id: str
    task_name: str
    status: str


class BackgroundTaskQueue(ABC):
    """Abstract interface for async/background processing engines."""

    @abstractmethod
    async def enqueue(
        self,
        task_name: str,
        payload: Mapping[str, Any],
        *,
        queue: str = "default",
    ) -> TaskDispatchResult:
        """Enqueue a task for deferred execution."""

    @abstractmethod
    async def get_status(self, task_id: str) -> str:
        """Return the current execution status of a task."""
