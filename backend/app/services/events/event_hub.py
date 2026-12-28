import asyncio
from typing import Any

from fastapi import WebSocket


class WorkspaceEventHub:
    """In-memory workspace-scoped WebSocket broadcast hub with bounded queues."""

    def __init__(self, *, max_queue_size: int = 100, max_message_bytes: int = 65536) -> None:
        self._max_queue_size = max_queue_size
        self._max_message_bytes = max_message_bytes
        self._connections: dict[tuple[str, str], dict[WebSocket, asyncio.Queue[dict[str, Any]]]] = {}
        self._reconnect_count = 0

    def _scope_key(self, owner_id: str, workspace_id: str) -> tuple[str, str]:
        return (owner_id, workspace_id)

    async def connect(
        self,
        websocket: WebSocket,
        *,
        owner_id: str,
        workspace_id: str,
        is_reconnect: bool = False,
    ) -> asyncio.Queue[dict[str, Any]]:
        await websocket.accept()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=self._max_queue_size)
        key = self._scope_key(owner_id, workspace_id)
        self._connections.setdefault(key, {})[websocket] = queue
        if is_reconnect:
            self._reconnect_count += 1
        return queue

    def disconnect(self, websocket: WebSocket, *, owner_id: str, workspace_id: str) -> None:
        key = self._scope_key(owner_id, workspace_id)
        bucket = self._connections.get(key)
        if not bucket:
            return
        bucket.pop(websocket, None)
        if not bucket:
            self._connections.pop(key, None)

    async def broadcast(
        self,
        *,
        owner_id: str,
        workspace_id: str,
        message: dict[str, Any],
    ) -> int:
        key = self._scope_key(owner_id, workspace_id)
        bucket = self._connections.get(key)
        if not bucket:
            return 0
        delivered = 0
        for _ws, queue in list(bucket.items()):
            # Backpressure: drop oldest item if subscriber queue is full
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(message)
                delivered += 1
            except asyncio.QueueFull:
                pass
        return delivered

    def active_connections(self, *, owner_id: str | None = None, workspace_id: str | None = None) -> int:
        if owner_id is not None and workspace_id is not None:
            return len(self._connections.get(self._scope_key(owner_id, workspace_id), {}))
        return sum(len(b) for b in self._connections.values())

    def stats(self) -> dict[str, int]:
        return {
            "active_connections": self.active_connections(),
            "active_workspaces": len(self._connections),
            "reconnect_count": self._reconnect_count,
        }


event_hub = WorkspaceEventHub()
