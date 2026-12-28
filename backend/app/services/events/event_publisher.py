from datetime import datetime, timedelta, timezone
import time
from typing import Any
from uuid import uuid4

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.database.models import (
    DomainEventRecord,
    EventDeliveryRecord,
    EventOutboxRecord,
)
from app.services.events.event_hub import event_hub
from app.services.events.models import EventEnvelope


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_event_backoff_seconds(attempt: int, *, base_seconds: int = 5, max_seconds: int = 120) -> int:
    return min(int(base_seconds * (2 ** max(0, attempt - 1))), max_seconds)


class TransactionalOutboxPublisher:
    """Persists domain events + outbox entries inside the caller's DB transaction."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def enqueue(
        self,
        envelope: EventEnvelope,
        *,
        max_attempts: int = 3,
    ) -> EventOutboxRecord:
        idem_key = envelope.resolved_idempotency_key()
        existing = (
            await self._session.execute(
                select(EventOutboxRecord).where(EventOutboxRecord.idempotency_key == idem_key)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing

        safe_payload = envelope.safe_payload()
        outbox = EventOutboxRecord(
            id=f"obx_{uuid4().hex}",
            event_id=envelope.event_id,
            event_type=envelope.event_type,
            event_version=envelope.event_version,
            owner_id=envelope.owner_id,
            workspace_id=envelope.workspace_id,
            aggregate_type=envelope.aggregate_type,
            aggregate_id=envelope.aggregate_id,
            correlation_id=envelope.correlation_id or envelope.event_id,
            causation_id=envelope.causation_id,
            idempotency_key=idem_key,
            payload_json=safe_payload,
            metadata_json=dict(envelope.metadata or {}),
            status="pending",
            attempt_count=0,
            max_attempts=max_attempts,
            occurred_at=envelope.occurred_at,
        )
        domain_rec = DomainEventRecord(
            event_id=envelope.event_id,
            sequence_number=int(time.time() * 1000),
            event_type=envelope.event_type,
            event_version=envelope.event_version,
            owner_id=envelope.owner_id,
            workspace_id=envelope.workspace_id,
            aggregate_type=envelope.aggregate_type,
            aggregate_id=envelope.aggregate_id,
            correlation_id=envelope.correlation_id or envelope.event_id,
            causation_id=envelope.causation_id,
            idempotency_key=idem_key,
            payload_json=safe_payload,
            metadata_json=dict(envelope.metadata or {}),
            processing_status="pending",
            occurred_at=envelope.occurred_at,
        )
        self._session.add(outbox)
        self._session.add(domain_rec)
        await self._session.flush()
        return outbox

    async def publish_pending_batch(
        self,
        *,
        batch_size: int = 50,
        base_backoff_seconds: int = 5,
        broker_publish: Any | None = None,
    ) -> dict[str, int]:
        """Claim pending/retryable outbox rows, publish to broker + WS hub, record delivery."""
        now = _utc_now()
        stmt = (
            select(EventOutboxRecord)
            .where(
                or_(
                    EventOutboxRecord.status == "pending",
                    and_(
                        EventOutboxRecord.status == "retrying",
                        or_(
                            EventOutboxRecord.next_retry_at.is_(None),
                            EventOutboxRecord.next_retry_at <= now,
                        ),
                    ),
                )
            )
            .order_by(EventOutboxRecord.created_at.asc())
            .limit(batch_size)
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        published = 0
        failed = 0

        for outbox in rows:
            t0 = time.monotonic()
            outbox.status = "publishing"
            outbox.claimed_at = now
            outbox.attempt_count = (outbox.attempt_count or 0) + 1
            await self._session.flush()

            try:
                if broker_publish is not None:
                    await broker_publish(outbox)
                ws_msg = {
                    "event_id": outbox.event_id,
                    "event_type": outbox.event_type,
                    "event_version": outbox.event_version,
                    "aggregate_type": outbox.aggregate_type,
                    "aggregate_id": outbox.aggregate_id,
                    "correlation_id": outbox.correlation_id,
                    "payload": outbox.payload_json,
                    "occurred_at": outbox.occurred_at.isoformat() if outbox.occurred_at else now.isoformat(),
                }
                await event_hub.broadcast(
                    owner_id=outbox.owner_id,
                    workspace_id=outbox.workspace_id,
                    message=ws_msg,
                )
                done_at = _utc_now()
                latency_ms = int((time.monotonic() - t0) * 1000)
                outbox.status = "published"
                outbox.published_at = done_at
                outbox.last_error = None
                domain_rec = await self._session.get(DomainEventRecord, outbox.event_id)
                if domain_rec:
                    domain_rec.published_at = done_at
                    domain_rec.processing_status = "published"
                self._session.add(
                    EventDeliveryRecord(
                        id=f"del_{uuid4().hex}",
                        event_id=outbox.event_id,
                        owner_id=outbox.owner_id,
                        workspace_id=outbox.workspace_id,
                        channel="outbox",
                        attempt_number=outbox.attempt_count,
                        status="delivered",
                        latency_ms=latency_ms,
                        delivered_at=done_at,
                    )
                )
                published += 1
            except Exception as exc:
                err_msg = f"Publish error: {type(exc).__name__}"
                outbox.last_error = err_msg
                if outbox.attempt_count >= outbox.max_attempts:
                    outbox.status = "failed"
                else:
                    delay = compute_event_backoff_seconds(
                        outbox.attempt_count, base_seconds=base_backoff_seconds
                    )
                    outbox.status = "retrying"
                    outbox.next_retry_at = _utc_now() + timedelta(seconds=delay)
                self._session.add(
                    EventDeliveryRecord(
                        id=f"del_{uuid4().hex}",
                        event_id=outbox.event_id,
                        owner_id=outbox.owner_id,
                        workspace_id=outbox.workspace_id,
                        channel="outbox",
                        attempt_number=outbox.attempt_count,
                        status="failed",
                        error_message=err_msg,
                    )
                )
                failed += 1

        await self._session.commit()
        return {"claimed": len(rows), "published": published, "failed": failed}

    async def recover_stale_claims(self, *, stale_seconds: int = 120) -> int:
        cutoff = _utc_now() - timedelta(seconds=stale_seconds)
        stmt = select(EventOutboxRecord).where(
            EventOutboxRecord.status == "publishing",
            EventOutboxRecord.claimed_at <= cutoff,
        )
        rows = list((await self._session.execute(stmt)).scalars().all())
        for row in rows:
            row.status = "retrying"
            row.next_retry_at = _utc_now()
            row.last_error = "Recovered from stale publishing claim."
        if rows:
            await self._session.commit()
        return len(rows)
