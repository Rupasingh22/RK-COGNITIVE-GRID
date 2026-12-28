import asyncio
from unittest.mock import AsyncMock

import pytest

from app.services.events.event_hub import WorkspaceEventHub
from app.services.events.event_publisher import compute_event_backoff_seconds
from app.services.events.event_registry import EventHandlerRegistry
from app.services.events.event_types import (
    EventCategory,
    EventType,
    category_for_event_type,
    severity_for_event_type,
)
from app.services.events.models import (
    EventEnvelope,
    build_idempotency_key,
    sanitize_event_payload,
)


def test_event_envelope_sanitization_and_idempotency() -> None:
    env = EventEnvelope(
        event_type=EventType.DOCUMENT_UPLOADED.value,
        owner_id="owner1",
        workspace_id="ws1",
        aggregate_type="document",
        aggregate_id="doc_123",
        payload={"filename": "spec.pdf", "api_key": "secret-123", "nested": {"password": "pw"}},
    )
    safe = env.safe_payload()
    assert safe["filename"] == "spec.pdf"
    assert safe["api_key"] == "[REDACTED]"
    assert safe["nested"]["password"] == "[REDACTED]"

    k1 = build_idempotency_key(
        event_type="document.uploaded",
        owner_id="o1",
        workspace_id="w1",
        aggregate_id="d1",
    )
    k2 = build_idempotency_key(
        event_type="document.uploaded",
        owner_id="o1",
        workspace_id="w1",
        aggregate_id="d1",
    )
    k3 = build_idempotency_key(
        event_type="document.uploaded",
        owner_id="o2",
        workspace_id="w1",
        aggregate_id="d1",
    )
    assert k1 == k2
    assert k1 != k3


def test_event_categories_and_severity() -> None:
    assert category_for_event_type(EventType.INGESTION_COMPLETED.value) == EventCategory.INGESTION.value
    assert category_for_event_type(EventType.KG_BUILD_COMPLETED.value) == EventCategory.KNOWLEDGE_GRAPH.value
    assert category_for_event_type(EventType.EMBEDDING_GENERATION_COMPLETED.value) == EventCategory.SEARCH.value
    assert category_for_event_type(EventType.RAG_ANSWER_GENERATED.value) == EventCategory.RAG.value
    assert category_for_event_type(EventType.MULTIMODAL_OCR_COMPLETED.value) == EventCategory.MULTIMODAL.value

    assert severity_for_event_type(EventType.INGESTION_FAILED.value) == "error"
    assert severity_for_event_type(EventType.JOB_RETRYING.value) == "warning"
    assert severity_for_event_type(EventType.JOB_COMPLETED.value) == "success"
    assert severity_for_event_type(EventType.JOB_STARTED.value) == "info"


def test_event_backoff_is_bounded() -> None:
    assert compute_event_backoff_seconds(1, base_seconds=5, max_seconds=120) == 5
    assert compute_event_backoff_seconds(2, base_seconds=5, max_seconds=120) == 10
    assert compute_event_backoff_seconds(10, base_seconds=5, max_seconds=120) == 120


def test_event_registry_deduplicates_handlers() -> None:
    reg = EventHandlerRegistry()

    async def h1(env, session):
        return None

    reg.register("document.uploaded", "handler_a", h1)
    reg.register("document.uploaded", "handler_a", h1)
    reg.register("*", "wildcard_a", h1)

    resolved = reg.get_handlers("document.uploaded")
    assert [n for n, _ in resolved] == ["handler_a", "wildcard_a"]


@pytest.mark.asyncio
async def test_websocket_hub_workspace_isolation_and_backpressure() -> None:
    hub = WorkspaceEventHub(max_queue_size=2)
    ws_a = AsyncMock()
    ws_b = AsyncMock()

    q_a = await hub.connect(ws_a, owner_id="owner1", workspace_id="ws1")
    q_b = await hub.connect(ws_b, owner_id="owner2", workspace_id="ws2", is_reconnect=True)

    delivered = await hub.broadcast(
        owner_id="owner1",
        workspace_id="ws1",
        message={"event_id": "e1"},
    )
    assert delivered == 1
    assert q_a.qsize() == 1
    assert q_b.qsize() == 0  # Strictly isolated

    # Backpressure drops oldest when queue is full
    await hub.broadcast(owner_id="owner1", workspace_id="ws1", message={"event_id": "e2"})
    await hub.broadcast(owner_id="owner1", workspace_id="ws1", message={"event_id": "e3"})
    assert q_a.qsize() == 2
    assert q_a.get_nowait()["event_id"] == "e2"

    hub.disconnect(ws_a, owner_id="owner1", workspace_id="ws1")
    assert hub.active_connections(owner_id="owner1", workspace_id="ws1") == 0
    assert hub.stats()["reconnect_count"] == 1


def test_event_routes_and_celery_tasks_registered() -> None:
    import app.infrastructure.tasks.tasks  # noqa: F401
    from app.infrastructure.tasks.celery_app import TASK_ROUTES, celery_app
    from app.main import app

    paths = set(app.openapi()["paths"].keys())
    expected = {
        "/api/v1/events/health",
        "/api/v1/events/stats",
        "/api/v1/events/stream",
        "/api/v1/events/history",
        "/api/v1/events/outbox",
        "/api/v1/events/outbox/publish",
        "/api/v1/events/dead-letters",
        "/api/v1/events/subscriptions",
        "/api/v1/events/notifications",
        "/api/v1/events/notifications/unread-count",
        "/api/v1/events/notifications/{notification_id}/read",
        "/api/v1/events/notifications/read-all",
        "/api/v1/events/{event_id}",
        "/api/v1/events/{event_id}/deliveries",
        "/api/v1/events/{event_id}/executions",
        "/api/v1/events/{event_id}/retry",
    }
    missing = expected - paths
    assert not missing, f"Missing event routes: {missing}"

    for task_name in (
        "rk_grid.tasks.publish_pending_outbox_events",
        "rk_grid.tasks.consume_domain_event",
        "rk_grid.tasks.recover_stale_event_deliveries",
    ):
        assert task_name in TASK_ROUTES
        assert task_name in celery_app.tasks
