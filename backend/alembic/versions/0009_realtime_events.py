"""Add Phase 11 real-time intelligence event pipeline tables.

Revision ID: 0009_realtime_events
Revises: 0008_multimodal_intelligence
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0009_realtime_events"
down_revision: Union[str, None] = "0008_multimodal_intelligence"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "event_outbox",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("event_id", sa.String(length=64), nullable=False, unique=True),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("event_version", sa.String(length=16), nullable=False, server_default="1.0"),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("aggregate_type", sa.String(length=64), nullable=False),
        sa.Column("aggregate_id", sa.String(length=128), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column("causation_id", sa.String(length=64), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_event_outbox_event_id", "event_outbox", ["event_id"])
    op.create_index("ix_event_outbox_event_type", "event_outbox", ["event_type"])
    op.create_index("ix_event_outbox_owner_workspace", "event_outbox", ["owner_id", "workspace_id"])
    op.create_index("ix_event_outbox_status_retry", "event_outbox", ["status", "next_retry_at"])
    op.create_index("ix_event_outbox_idempotency", "event_outbox", ["idempotency_key"], unique=True)
    op.create_index("ix_event_outbox_created_at", "event_outbox", ["created_at"])

    op.create_table(
        "domain_events",
        sa.Column("event_id", sa.String(length=64), primary_key=True),
        sa.Column("sequence_number", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("event_version", sa.String(length=16), nullable=False, server_default="1.0"),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("aggregate_type", sa.String(length=64), nullable=False),
        sa.Column("aggregate_id", sa.String(length=128), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=True),
        sa.Column("causation_id", sa.String(length=64), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("processing_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_domain_events_owner_workspace", "domain_events", ["owner_id", "workspace_id"])
    op.create_index("ix_domain_events_type_created", "domain_events", ["event_type", "created_at"])
    op.create_index("ix_domain_events_aggregate", "domain_events", ["aggregate_type", "aggregate_id"])
    op.create_index("ix_domain_events_idempotency", "domain_events", ["idempotency_key"], unique=True)
    op.create_index("ix_domain_events_seq", "domain_events", ["sequence_number"])

    op.create_table(
        "event_deliveries",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("event_id", sa.String(length=64), sa.ForeignKey("domain_events.event_id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=64), nullable=False, server_default="celery"),
        sa.Column("attempt_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_event_deliveries_owner_workspace", "event_deliveries", ["owner_id", "workspace_id"])
    op.create_index("ix_event_deliveries_event_status", "event_deliveries", ["event_id", "status"])

    op.create_table(
        "event_handler_executions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("event_id", sa.String(length=64), sa.ForeignKey("domain_events.event_id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), nullable=False),
        sa.Column("handler_name", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_event_handler_exec_owner_ws", "event_handler_executions", ["owner_id", "workspace_id"])
    op.create_index("ix_event_handler_exec_event_handler", "event_handler_executions", ["event_id", "handler_name"], unique=True)

    op.create_table(
        "event_subscriptions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("enabled_categories_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("enabled_event_types_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("notifications_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("websocket_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_event_subs_owner_workspace", "event_subscriptions", ["owner_id", "workspace_id"], unique=True)

    op.create_table(
        "user_notifications",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_id", sa.String(length=64), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="info"),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=True),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_user_notif_owner_workspace", "user_notifications", ["owner_id", "workspace_id"])
    op.create_index("ix_user_notif_read_created", "user_notifications", ["is_read", "created_at"])
    op.create_index("ix_user_notif_idempotency", "user_notifications", ["idempotency_key"], unique=True)

    op.create_table(
        "event_dead_letters",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("event_id", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("handler_name", sa.String(length=128), nullable=True),
        sa.Column("failure_stage", sa.String(length=32), nullable=False, server_default="consume"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="dead_letter"),
        sa.Column("retried_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_event_dlq_owner_workspace", "event_dead_letters", ["owner_id", "workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_event_dlq_owner_workspace", table_name="event_dead_letters")
    op.drop_table("event_dead_letters")

    op.drop_index("ix_user_notif_idempotency", table_name="user_notifications")
    op.drop_index("ix_user_notif_read_created", table_name="user_notifications")
    op.drop_index("ix_user_notif_owner_workspace", table_name="user_notifications")
    op.drop_table("user_notifications")

    op.drop_index("ix_event_subs_owner_workspace", table_name="event_subscriptions")
    op.drop_table("event_subscriptions")

    op.drop_index("ix_event_handler_exec_event_handler", table_name="event_handler_executions")
    op.drop_index("ix_event_handler_exec_owner_ws", table_name="event_handler_executions")
    op.drop_table("event_handler_executions")

    op.drop_index("ix_event_deliveries_event_status", table_name="event_deliveries")
    op.drop_index("ix_event_deliveries_owner_workspace", table_name="event_deliveries")
    op.drop_table("event_deliveries")

    op.drop_index("ix_domain_events_seq", table_name="domain_events")
    op.drop_index("ix_domain_events_idempotency", table_name="domain_events")
    op.drop_index("ix_domain_events_aggregate", table_name="domain_events")
    op.drop_index("ix_domain_events_type_created", table_name="domain_events")
    op.drop_index("ix_domain_events_owner_workspace", table_name="domain_events")
    op.drop_table("domain_events")

    op.drop_index("ix_event_outbox_created_at", table_name="event_outbox")
    op.drop_index("ix_event_outbox_idempotency", table_name="event_outbox")
    op.drop_index("ix_event_outbox_status_retry", table_name="event_outbox")
    op.drop_index("ix_event_outbox_owner_workspace", table_name="event_outbox")
    op.drop_index("ix_event_outbox_event_type", table_name="event_outbox")
    op.drop_index("ix_event_outbox_event_id", table_name="event_outbox")
    op.drop_table("event_outbox")
