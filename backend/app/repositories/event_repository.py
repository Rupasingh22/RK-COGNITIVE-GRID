from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    DomainEventRecord,
    EventDeadLetterRecord,
    EventDeliveryRecord,
    EventHandlerExecutionRecord,
    EventOutboxRecord,
    EventSubscriptionRecord,
    UserNotificationRecord,
)
from app.services.events.event_types import ALL_EVENT_CATEGORIES


class EventRepository:
    """Owner/workspace-isolated PostgreSQL repository for Phase 11 events & notifications."""

    def __init__(self, session: AsyncSession, *, owner_id: str, workspace_id: str) -> None:
        self._session = session
        self._owner_id = owner_id
        self._workspace_id = workspace_id

    async def list_events(
        self,
        *,
        event_type: str | None = None,
        aggregate_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[DomainEventRecord]:
        stmt = select(DomainEventRecord).where(
            DomainEventRecord.owner_id == self._owner_id,
            DomainEventRecord.workspace_id == self._workspace_id,
        )
        if event_type:
            stmt = stmt.where(DomainEventRecord.event_type == event_type)
        if aggregate_id:
            stmt = stmt.where(DomainEventRecord.aggregate_id == aggregate_id)
        if status:
            stmt = stmt.where(DomainEventRecord.processing_status == status)
        stmt = stmt.order_by(DomainEventRecord.created_at.desc()).limit(limit).offset(offset)
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_event(self, event_id: str) -> DomainEventRecord | None:
        stmt = select(DomainEventRecord).where(
            DomainEventRecord.event_id == event_id,
            DomainEventRecord.owner_id == self._owner_id,
            DomainEventRecord.workspace_id == self._workspace_id,
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_deliveries(self, event_id: str) -> list[EventDeliveryRecord]:
        stmt = (
            select(EventDeliveryRecord)
            .where(
                EventDeliveryRecord.event_id == event_id,
                EventDeliveryRecord.owner_id == self._owner_id,
                EventDeliveryRecord.workspace_id == self._workspace_id,
            )
            .order_by(EventDeliveryRecord.attempt_number.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_executions(self, event_id: str) -> list[EventHandlerExecutionRecord]:
        stmt = select(EventHandlerExecutionRecord).where(
            EventHandlerExecutionRecord.event_id == event_id,
            EventHandlerExecutionRecord.owner_id == self._owner_id,
            EventHandlerExecutionRecord.workspace_id == self._workspace_id,
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_outbox(self, *, status: str | None = None, limit: int = 50) -> list[EventOutboxRecord]:
        stmt = select(EventOutboxRecord).where(
            EventOutboxRecord.owner_id == self._owner_id,
            EventOutboxRecord.workspace_id == self._workspace_id,
        )
        if status:
            stmt = stmt.where(EventOutboxRecord.status == status)
        stmt = stmt.order_by(EventOutboxRecord.created_at.desc()).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())

    async def list_dead_letters(self, *, limit: int = 50) -> list[EventDeadLetterRecord]:
        stmt = (
            select(EventDeadLetterRecord)
            .where(
                EventDeadLetterRecord.owner_id == self._owner_id,
                EventDeadLetterRecord.workspace_id == self._workspace_id,
            )
            .order_by(EventDeadLetterRecord.created_at.desc())
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_or_create_subscription(self) -> EventSubscriptionRecord:
        stmt = select(EventSubscriptionRecord).where(
            EventSubscriptionRecord.owner_id == self._owner_id,
            EventSubscriptionRecord.workspace_id == self._workspace_id,
        )
        sub = (await self._session.execute(stmt)).scalar_one_or_none()
        if sub is not None:
            return sub
        sub = EventSubscriptionRecord(
            id=f"sub_{self._owner_id[:16]}_{self._workspace_id[:16]}",
            owner_id=self._owner_id,
            workspace_id=self._workspace_id,
            enabled_categories_json=list(ALL_EVENT_CATEGORIES),
            enabled_event_types_json=[],
            notifications_enabled=True,
            websocket_enabled=True,
        )
        self._session.add(sub)
        await self._session.flush()
        await self._session.refresh(sub)
        return sub

    async def list_notifications(
        self,
        *,
        unread_only: bool = False,
        category: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[UserNotificationRecord]:
        stmt = select(UserNotificationRecord).where(
            UserNotificationRecord.owner_id == self._owner_id,
            UserNotificationRecord.workspace_id == self._workspace_id,
        )
        if unread_only:
            stmt = stmt.where(UserNotificationRecord.is_read.is_(False))
        if category:
            stmt = stmt.where(UserNotificationRecord.category == category)
        stmt = stmt.order_by(UserNotificationRecord.created_at.desc()).limit(limit).offset(offset)
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_unread_notifications(self) -> int:
        stmt = select(func.count(UserNotificationRecord.id)).where(
            UserNotificationRecord.owner_id == self._owner_id,
            UserNotificationRecord.workspace_id == self._workspace_id,
            UserNotificationRecord.is_read.is_(False),
        )
        return int((await self._session.execute(stmt)).scalar_one() or 0)

    async def mark_notification_read(self, notification_id: str) -> UserNotificationRecord | None:
        stmt = select(UserNotificationRecord).where(
            UserNotificationRecord.id == notification_id,
            UserNotificationRecord.owner_id == self._owner_id,
            UserNotificationRecord.workspace_id == self._workspace_id,
        )
        rec = (await self._session.execute(stmt)).scalar_one_or_none()
        if rec is None:
            return None
        rec.is_read = True
        rec.read_at = datetime.now(timezone.utc)
        await self._session.flush()
        return rec

    async def mark_all_notifications_read(self) -> int:
        now = datetime.now(timezone.utc)
        stmt = (
            update(UserNotificationRecord)
            .where(
                UserNotificationRecord.owner_id == self._owner_id,
                UserNotificationRecord.workspace_id == self._workspace_id,
                UserNotificationRecord.is_read.is_(False),
            )
            .values(is_read=True, read_at=now)
        )
        res = await self._session.execute(stmt)
        return int(res.rowcount or 0)

    async def get_stats(self) -> dict:
        total_events = int(
            (
                await self._session.execute(
                    select(func.count(DomainEventRecord.event_id)).where(
                        DomainEventRecord.owner_id == self._owner_id,
                        DomainEventRecord.workspace_id == self._workspace_id,
                    )
                )
            ).scalar_one()
            or 0
        )
        obx_rows = (
            await self._session.execute(
                select(EventOutboxRecord.status, func.count(EventOutboxRecord.id))
                .where(
                    EventOutboxRecord.owner_id == self._owner_id,
                    EventOutboxRecord.workspace_id == self._workspace_id,
                )
                .group_by(EventOutboxRecord.status)
            )
        ).all()
        obx_map = {str(r[0]): int(r[1]) for r in obx_rows}
        dlq_count = int(
            (
                await self._session.execute(
                    select(func.count(EventDeadLetterRecord.id)).where(
                        EventDeadLetterRecord.owner_id == self._owner_id,
                        EventDeadLetterRecord.workspace_id == self._workspace_id,
                    )
                )
            ).scalar_one()
            or 0
        )
        avg_pub = (
            await self._session.execute(
                select(func.avg(EventDeliveryRecord.latency_ms)).where(
                    EventDeliveryRecord.owner_id == self._owner_id,
                    EventDeliveryRecord.workspace_id == self._workspace_id,
                    EventDeliveryRecord.status == "delivered",
                )
            )
        ).scalar_one()
        avg_proc = (
            await self._session.execute(
                select(func.avg(EventHandlerExecutionRecord.duration_ms)).where(
                    EventHandlerExecutionRecord.owner_id == self._owner_id,
                    EventHandlerExecutionRecord.workspace_id == self._workspace_id,
                    EventHandlerExecutionRecord.status == "completed",
                )
            )
        ).scalar_one()
        return {
            "total_events": total_events,
            "published_events": obx_map.get("published", 0),
            "pending_outbox": obx_map.get("pending", 0) + obx_map.get("retrying", 0),
            "failed_publications": obx_map.get("failed", 0),
            "dead_letter_count": dlq_count,
            "avg_publish_latency_ms": round(float(avg_pub), 2) if avg_pub is not None else None,
            "avg_processing_latency_ms": round(float(avg_proc), 2) if avg_proc is not None else None,
            "unread_notifications": await self.count_unread_notifications(),
        }
