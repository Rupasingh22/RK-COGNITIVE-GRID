from collections.abc import Awaitable, Callable
from typing import Any

from app.services.events.models import EventEnvelope

EventHandler = Callable[[EventEnvelope, Any], Awaitable[None]]


class EventHandlerRegistry:
    """Explicit handler registration registry (no unsafe dynamic imports)."""

    def __init__(self) -> None:
        self._handlers: dict[str, list[tuple[str, EventHandler]]] = {}
        self._wildcard_handlers: list[tuple[str, EventHandler]] = []

    def register(
        self,
        event_type: str,
        handler_name: str,
        handler: EventHandler,
    ) -> None:
        if event_type == "*":
            if not any(n == handler_name for n, _ in self._wildcard_handlers):
                self._wildcard_handlers.append((handler_name, handler))
            return
        bucket = self._handlers.setdefault(event_type, [])
        if not any(n == handler_name for n, _ in bucket):
            bucket.append((handler_name, handler))

    def get_handlers(self, event_type: str) -> list[tuple[str, EventHandler]]:
        exact = list(self._handlers.get(event_type, []))
        return exact + list(self._wildcard_handlers)


default_registry = EventHandlerRegistry()
