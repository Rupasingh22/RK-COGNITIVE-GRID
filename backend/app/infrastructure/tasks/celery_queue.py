from typing import Any, Mapping

from celery import Celery
from celery.result import AsyncResult

from app.infrastructure.tasks.celery_app import celery_app as default_celery_app
from app.infrastructure.tasks.interfaces import BackgroundTaskQueue, TaskDispatchResult


class CeleryTaskQueue(BackgroundTaskQueue):
    """Concrete Celery + Redis implementation of BackgroundTaskQueue."""

    def __init__(self, app: Celery | None = None) -> None:
        self._app = app or default_celery_app

    async def enqueue(
        self,
        task_name: str,
        payload: Mapping[str, Any],
        *,
        queue: str = "processing",
        priority: int = 5,
        task_id: str | None = None,
        countdown: int | None = None,
    ) -> TaskDispatchResult:
        kwargs = dict(payload)
        options: dict[str, Any] = {
            "queue": queue,
            "priority": max(0, min(9, priority)),
        }
        if task_id:
            options["task_id"] = task_id
        if countdown and countdown > 0:
            options["countdown"] = countdown

        async_result: AsyncResult = self._app.send_task(task_name, kwargs=kwargs, **options)
        return TaskDispatchResult(
            task_id=str(async_result.id),
            task_name=task_name,
            status="queued",
        )

    async def get_status(self, task_id: str) -> str:
        result = AsyncResult(task_id, app=self._app)
        return str(result.state or "UNKNOWN").lower()

    def revoke(self, task_id: str, *, terminate: bool = False) -> None:
        self._app.control.revoke(task_id, terminate=terminate)

    def inspect_workers(self) -> dict[str, Any]:
        inspector = self._app.control.inspect(timeout=1.5)
        try:
            ping = inspector.ping() or {}
            active = inspector.active() or {}
            reserved = inspector.reserved() or {}
            stats = inspector.stats() or {}
            return {
                "ping": ping,
                "active": active,
                "reserved": reserved,
                "stats": stats,
            }
        except Exception:
            return {"ping": {}, "active": {}, "reserved": {}, "stats": {}}
