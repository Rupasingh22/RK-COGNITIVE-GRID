"""Add Phase 6 distributed_jobs, distributed_job_attempts, and worker_heartbeats tables.

Revision ID: 0004_distributed_processing
Revises: 0003_document_processing
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_distributed_processing"
down_revision: Union[str, None] = "0003_document_processing"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "distributed_jobs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=True),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("task_type", sa.String(length=64), nullable=False),
        sa.Column("queue_name", sa.String(length=64), nullable=False, server_default="processing"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("stage", sa.String(length=64), nullable=False, server_default="queued"),
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("worker_name", sa.String(length=256), nullable=True),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("execution_duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_category", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("result_summary_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_distributed_jobs_celery_task_id", "distributed_jobs", ["celery_task_id"])
    op.create_index("ix_distributed_jobs_document_id", "distributed_jobs", ["document_id"])
    op.create_index("ix_distributed_jobs_workspace_id", "distributed_jobs", ["workspace_id"])
    op.create_index("ix_distributed_jobs_owner_id", "distributed_jobs", ["owner_id"])
    op.create_index("ix_distributed_jobs_task_type", "distributed_jobs", ["task_type"])
    op.create_index("ix_distributed_jobs_queue_name", "distributed_jobs", ["queue_name"])
    op.create_index("ix_distributed_jobs_status", "distributed_jobs", ["status"])
    op.create_index("ix_dist_jobs_owner_workspace", "distributed_jobs", ["owner_id", "workspace_id"])
    op.create_index("ix_dist_jobs_doc_status", "distributed_jobs", ["document_id", "status"])
    op.create_index("ix_dist_jobs_queue_status", "distributed_jobs", ["queue_name", "status"])

    op.create_table(
        "distributed_job_attempts",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("job_id", sa.String(length=64), sa.ForeignKey("distributed_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("worker_name", sa.String(length=256), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="running"),
        sa.Column("error_category", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("execution_duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_distributed_job_attempts_job_id", "distributed_job_attempts", ["job_id"])
    op.create_index("ix_dist_attempts_job_num", "distributed_job_attempts", ["job_id", "attempt_number"])

    op.create_table(
        "worker_heartbeats",
        sa.Column("worker_name", sa.String(length=256), primary_key=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="online"),
        sa.Column("queues_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("concurrency", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("active_tasks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_tasks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_tasks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_worker_heartbeats_status", "worker_heartbeats", ["status"])


def downgrade() -> None:
    op.drop_index("ix_worker_heartbeats_status", table_name="worker_heartbeats")
    op.drop_table("worker_heartbeats")

    op.drop_index("ix_dist_attempts_job_num", table_name="distributed_job_attempts")
    op.drop_index("ix_distributed_job_attempts_job_id", table_name="distributed_job_attempts")
    op.drop_table("distributed_job_attempts")

    op.drop_index("ix_dist_jobs_queue_status", table_name="distributed_jobs")
    op.drop_index("ix_dist_jobs_doc_status", table_name="distributed_jobs")
    op.drop_index("ix_dist_jobs_owner_workspace", table_name="distributed_jobs")
    op.drop_index("ix_distributed_jobs_status", table_name="distributed_jobs")
    op.drop_index("ix_distributed_jobs_queue_name", table_name="distributed_jobs")
    op.drop_index("ix_distributed_jobs_task_type", table_name="distributed_jobs")
    op.drop_index("ix_distributed_jobs_owner_id", table_name="distributed_jobs")
    op.drop_index("ix_distributed_jobs_workspace_id", table_name="distributed_jobs")
    op.drop_index("ix_distributed_jobs_document_id", table_name="distributed_jobs")
    op.drop_index("ix_distributed_jobs_celery_task_id", table_name="distributed_jobs")
    op.drop_table("distributed_jobs")