from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import NotFoundException
from app.repositories.event_repository import EventRepository
from app.schemas.events import (
    DeadLetterResponse,
    DomainEventResponse,
    EventDeliveryResponse,
    EventHandlerExecutionResponse,
    NotificationResponse,
    OutboxEventResponse,
    SubscriptionResponse,
    SubscriptionUpdateRequest,
)
from app.services.events.event_consumer import EventConsumer
from app.services.events.event_hub import event_hub
from app.services.events.event_publisher import TransactionalOutboxPublisher
from app.services.events.models import EventEnvelope
from app.services.file_validation_service import validate_scope_identifier


class EventService:
    """High-level Phase 11 Real-Time Intelligence Event service."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        owner_id: str,
        workspace_id: str,
    ) -> None:
        self._session = session
        self._settings = settings
        self._owner_id = validate_scope_identifier(owner_id, "owner_id")
        self._workspace_id = validate_scope_identifier(workspace_id, "workspace_id")
        self._repo = EventRepository(session, owner_id=self._owner_id, workspace_id=self._workspace_id)

    async def get_stats(self) -> dict[str, Any]:
        db_stats = await self._repo.get_stats()
        return {
            "workspace_id": self._workspace_id,
            **db_stats,
            "websocket": event_hub.stats(),
        }

    async def list_history(
        self,
        *,
        event_type: str | None = None,
        aggregate_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DomainEventResponse]:
        items = await self._repo.list_events(
            event_type=event_type,
            aggregate_id=aggregate_id,
            status=status,
            limit=limit,
            offset=offset,
        )
        return [DomainEventResponse.model_validate(i) for i in items]

    async def get_event(self, event_id: str) -> DomainEventResponse:
        ev = await self._repo.get_event(event_id)
        if ev is None:
            raise NotFoundException(f"Event '{event_id}' not found.")
        return DomainEventResponse.model_validate(ev)

    async def get_deliveries(self, event_id: str) -> list[EventDeliveryResponse]:
        items = await self._repo.list_deliveries(event_id)
        return [EventDeliveryResponse.model_validate(i) for i in items]

    async def get_executions(self, event_id: str) -> list[EventHandlerExecutionResponse]:
        items = await self._repo.list_executions(event_id)
        return [EventHandlerExecutionResponse.model_validate(i) for i in items]

    async def list_outbox(self, *, status: str | None = None, limit: int = 50) -> list[OutboxEventResponse]:
        items = await self._repo.list_outbox(status=status, limit=limit)
        return [OutboxEventResponse.model_validate(i) for i in items]

    async def list_dead_letters(self, *, limit: int = 50) -> list[DeadLetterResponse]:
        items = await self._repo.list_dead_letters(limit=limit)
        return [DeadLetterResponse.model_validate(i) for i in items]

    async def retry_event(self, event_id: str) -> dict[str, Any]:
        ev = await self._repo.get_event(event_id)
        if ev is None:
            raise NotFoundException(f"Event '{event_id}' not found.")
        envelope = EventEnvelope(
            event_id=ev.event_id,
            event_type=ev.event_type,
            event_version=ev.event_version,
            owner_id=ev.owner_id,
            workspace_id=ev.workspace_id,
            aggregate_type=ev.aggregate_type,
            aggregate_id=ev.aggregate_id,
            correlation_id=ev.correlation_id,
            causation_id=ev.causation_id,
            idempotency_key=ev.idempotency_key,
            payload=ev.payload_json or {},
            metadata=ev.metadata_json or {},
            occurred_at=ev.occurred_at,
        )
        consumer = EventConsumer(self._session, max_attempts=self._settings.event_max_retry_attempts)
        result = await consumer.consume(envelope)
        return {"event_id": event_id, **result}

    async def publish_outbox_now(self) -> dict[str, int]:
        publisher = TransactionalOutboxPublisher(self._session)
        return await publisher.publish_pending_batch(
            batch_size=self._settings.event_outbox_batch_size,
            base_backoff_seconds=self._settings.event_retry_backoff_base_seconds,
        )

    async def get_subscriptions(self) -> SubscriptionResponse:
        sub = await self._repo.get_or_create_subscription()
        await self._session.commit()
        return SubscriptionResponse.model_validate(sub)

    async def update_subscriptions(self, payload: SubscriptionUpdateRequest) -> SubscriptionResponse:
        sub = await self._repo.get_or_create_subscription()
        sub.enabled_categories_json = list(payload.enabled_categories_json)
        sub.enabled_event_types_json = list(payload.enabled_event_types_json)
        sub.notifications_enabled = payload.notifications_enabled
        sub.websocket_enabled = payload.websocket_enabled
        await self._session.commit()
        await self._session.refresh(sub)
        return SubscriptionResponse.model_validate(sub)

    async def list_notifications(
        self,
        *,
        unread_only: bool = False,
        category: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[NotificationResponse]:
        items = await self._repo.list_notifications(
            unread_only=unread_only,
            category=category,
            limit=limit,
            offset=offset,
        )
        return [NotificationResponse.model_validate(i) for i in items]

    async def unread_count(self) -> int:
        return await self._repo.count_unread_notifications()

    async def mark_read(self, notification_id: str) -> NotificationResponse:
        rec = await self._repo.mark_notification_read(notification_id)
        if rec is None:
            raise NotFoundException(f"Notification '{notification_id}' not found.")
        await self._session.commit()
        return NotificationResponse.model_validate(rec)

    async def mark_all_read(self) -> dict[str, int]:
        updated = await self._repo.mark_all_notifications_read()
        await self._session.commit()
        return {"marked_read": updated}
