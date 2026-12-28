from celery import Celery
from kombu import Queue

from app.core.config import get_settings

TASK_QUEUES = (
    Queue("default", routing_key="default"),
    Queue("ingestion", routing_key="ingestion"),
    Queue("processing", routing_key="processing"),
    Queue("priority", routing_key="priority"),
)

TASK_ROUTES = {
    "rk_grid.tasks.process_document": {"queue": "processing", "routing_key": "processing"},
    "rk_grid.tasks.process_document_priority": {"queue": "priority", "routing_key": "priority"},
    "rk_grid.tasks.build_knowledge_graph": {"queue": "processing", "routing_key": "processing"},
    "rk_grid.tasks.embed_document": {"queue": "processing", "routing_key": "processing"},
    "rk_grid.tasks.process_multimodal_document": {"queue": "processing", "routing_key": "processing"},
    "rk_grid.tasks.publish_pending_outbox_events": {"queue": "default", "routing_key": "default"},
    "rk_grid.tasks.consume_domain_event": {"queue": "default", "routing_key": "default"},
    "rk_grid.tasks.recover_stale_event_deliveries": {"queue": "default", "routing_key": "default"},
    "rk_grid.tasks.worker_heartbeat": {"queue": "default", "routing_key": "default"},
}


def create_celery_app() -> Celery:
    """Create and configure the RK-COGNITIVE-GRID Celery application."""
    settings = get_settings()
    app = Celery(
        "rk_cognitive_grid",
        broker=settings.resolved_celery_broker_url,
        backend=settings.resolved_celery_result_backend,
        include=["app.infrastructure.tasks.tasks"],
    )
    app.conf.update(
        task_queues=TASK_QUEUES,
        task_routes=TASK_ROUTES,
        task_default_queue="default",
        task_default_routing_key="default",
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        # Reliability & graceful failure handling
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        worker_concurrency=settings.celery_worker_concurrency,
        worker_send_task_events=True,
        task_send_sent_event=True,
        task_track_started=True,
        # Execution limits
        task_soft_time_limit=settings.celery_task_soft_time_limit_seconds,
        task_time_limit=settings.celery_task_hard_time_limit_seconds,
        # Result expiry (PostgreSQL remains authoritative job history)
        result_expires=3600,
        # Broker resilience
        broker_connection_retry_on_startup=True,
        broker_transport_options={
            "visibility_timeout": max(3600, settings.celery_task_hard_time_limit_seconds * 4),
            "priority_steps": [0, 3, 6, 9],
        },
        task_always_eager=settings.celery_always_eager,
        task_eager_propagates=False,
    )
    return app


celery_app = create_celery_app()
