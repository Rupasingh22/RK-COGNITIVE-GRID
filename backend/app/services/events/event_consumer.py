import time
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    DomainEventRecord,
    EventDeadLetterRecord,
    EventHandlerExecutionRecord,
    EventSubscriptionRecord,
    UserNotificationRecord,
)
from app.services.events.event_registry import EventHandlerRegistry, default_registry
from app.services.events.event_types import category_for_event_type, severity_for_event_type
from app.services.events.models import EventEnvelope


async def notification_handler(envelope: EventEnvelope, session: AsyncSession) -> None:
    """Create an idempotent in-app notification strictly from a real domain event."""
    sub = (
        await session.execute(
            select(EventSubscriptionRecord).where(
                EventSubscriptionRecord.owner_id == envelope.owner_id,
                EventSubscriptionRecord.workspace_id == envelope.workspace_id,
            )
        )
    ).scalar_one_or_none()

    if sub is not None and not sub.notifications_enabled:
        return

    category = category_for_event_type(envelope.event_type)
    if sub is not None and sub.enabled_categories_json and category not in sub.enabled_categories_json:
        return

    notif_idem = f"notif_{envelope.resolved_idempotency_key()}"
    existing = (
        await session.execute(
            select(UserNotificationRecord).where(UserNotificationRecord.idempotency_key == notif_idem)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return

    title = envelope.event_type.replace(".", " ").title()
    msg = str(
        envelope.payload.get("message")
        or f"{title} for {envelope.aggregate_type} ({envelope.aggregate_id})"
    )
    session.add(
        UserNotificationRecord(
            id=f"ntf_{uuid4().hex}",
            owner_id=envelope.owner_id,
            workspace_id=envelope.workspace_id,
            event_id=envelope.event_id,
            idempotency_key=notif_idem,
            category=category,
            severity=severity_for_event_type(envelope.event_type),
            title=title[:200],
            message=msg[:1000],
            resource_type=envelope.aggregate_type,
            resource_id=envelope.aggregate_id,
        )
    )
    await session.flush()


# Explicit registration of default notification handler
default_registry.register("*", "in_app_notification", notification_handler)


class EventConsumer:
    """Idempotent event consumer with execution tracking and dead-letter handling."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        registry: EventHandlerRegistry | None = None,
        max_attempts: int = 3,
    ) -> None:
        self._session = session
        self._registry = registry or default_registry
        self._max_attempts = max_attempts

    async def consume(self, envelope: EventEnvelope) -> dict[str, int]:
        handlers = self._registry.get_handlers(envelope.event_type)
        succeeded = 0
        skipped = 0
        dead_lettered = 0

        for handler_name, handler_fn in handlers:
            existing = (
                await self._session.execute(
                    select(EventHandlerExecutionRecord).where(
                        EventHandlerExecutionRecord.event_id == envelope.event_id,
                        EventHandlerExecutionRecord.handler_name == handler_name,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None and existing.status == "completed":
                skipped += 1
                continue

            t0 = time.monotonic()
            attempt = (existing.attempt_count if existing else 0) + 1
            try:
                await handler_fn(envelope, self._session)
                dur_ms = int((time.monotonic() - t0) * 1000)
                if existing is not None:
                    existing.status = "completed"
                    existing.attempt_count = attempt
                    existing.duration_ms = dur_ms
                    existing.error_message = None
                else:
                    self._session.add(
                        EventHandlerExecutionRecord(
                            id=f"ehe_{uuid4().hex}",
                            event_id=envelope.event_id,
                            owner_id=envelope.owner_id,
                            workspace_id=envelope.workspace_id,
                            handler_name=handler_name,
                            status="completed",
                            attempt_count=attempt,
                            duration_ms=dur_ms,
                        )
                    )
                succeeded += 1
            except Exception as exc:
                err_msg = f"{type(exc).__name__}: {str(exc)[:300]}"
                if existing is not None:
                    existing.status = "failed"
                    existing.attempt_count = attempt
                    existing.error_message = err_msg
                else:
                    self._session.add(
                        EventHandlerExecutionRecord(
                            id=f"ehe_{uuid4().hex}",
                            event_id=envelope.event_id,
                            owner_id=envelope.owner_id,
                            workspace_id=envelope.workspace_id,
                            handler_name=handler_name,
                            status="failed",
                            attempt_count=attempt,
                            error_message=err_msg,
                        )
                    )
                if attempt >= self._max_attempts:
                    self._session.add(
                        EventDeadLetterRecord(
                            id=f"dlq_{uuid4().hex}",
                            event_id=envelope.event_id,
                            event_type=envelope.event_type,
                            owner_id=envelope.owner_id,
                            workspace_id=envelope.workspace_id,
                            handler_name=handler_name,
                            failure_stage="consume",
                            attempt_count=attempt,
                            error_message=err_msg,
                            payload_json=envelope.safe_payload(),
                            status="dead_letter",
                        )
                    )
                    dead_lettered += 1

        domain_rec = await self._session.get(DomainEventRecord, envelope.event_id)
        if domain_rec is not None:
            domain_rec.processing_status = "dead_letter" if dead_lettered > 0 else "processed"

        await self._session.commit()
        return {"succeeded": succeeded, "skipped": skipped, "dead_lettered": dead_lettered}
