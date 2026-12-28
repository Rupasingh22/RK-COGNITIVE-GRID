"""Add Phase 10 multimodal intelligence tables.

Revision ID: 0008_multimodal_intelligence
Revises: 0007_rag_engine
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008_multimodal_intelligence"
down_revision: Union[str, None] = "0007_rag_engine"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "multimodal_processing_jobs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("media_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("stage", sa.String(length=64), nullable=False, server_default="queued"),
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("provider_summary_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("warnings_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("execution_duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mm_jobs_owner_workspace", "multimodal_processing_jobs", ["owner_id", "workspace_id"])
    op.create_index("ix_mm_jobs_doc_status", "multimodal_processing_jobs", ["document_id", "status"])

    op.create_table(
        "multimodal_content",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("media_type", sa.String(length=32), nullable=False),
        sa.Column("content_type", sa.String(length=64), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=True),
        sa.Column("structured_content_json", sa.JSON(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("sheet_name", sa.String(length=255), nullable=True),
        sa.Column("timestamp_start_ms", sa.Integer(), nullable=True),
        sa.Column("timestamp_end_ms", sa.Integer(), nullable=True),
        sa.Column("frame_number", sa.Integer(), nullable=True),
        sa.Column("bounding_box_json", sa.JSON(), nullable=True),
        sa.Column("source_reference", sa.String(length=256), nullable=True),
        sa.Column("provider_name", sa.String(length=128), nullable=False, server_default="native"),
        sa.Column("provider_version", sa.String(length=64), nullable=False, server_default="1.0.0"),
        sa.Column("extraction_status", sa.String(length=32), nullable=False, server_default="completed"),
        sa.Column("error_details", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mm_content_owner_workspace", "multimodal_content", ["owner_id", "workspace_id"])
    op.create_index("ix_mm_content_doc_type", "multimodal_content", ["document_id", "content_type"])

    op.create_table(
        "multimodal_assets",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("asset_type", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("content_type", sa.String(length=128), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sha256_hash", sa.String(length=64), nullable=True),
        sa.Column("timestamp_ms", sa.Integer(), nullable=True),
        sa.Column("frame_number", sa.Integer(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mm_assets_owner_workspace", "multimodal_assets", ["owner_id", "workspace_id"])

    op.create_table(
        "multimodal_segments",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("segment_order", sa.Integer(), nullable=False),
        sa.Column("segment_type", sa.String(length=64), nullable=False),
        sa.Column("text_content", sa.Text(), nullable=True),
        sa.Column("speaker_label", sa.String(length=128), nullable=True),
        sa.Column("language", sa.String(length=32), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("timestamp_start_ms", sa.Integer(), nullable=True),
        sa.Column("timestamp_end_ms", sa.Integer(), nullable=True),
        sa.Column("frame_number", sa.Integer(), nullable=True),
        sa.Column("asset_id", sa.String(length=64), nullable=True),
        sa.Column("provider_name", sa.String(length=128), nullable=False, server_default="native"),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_mm_segments_doc_order", "multimodal_segments", ["document_id", "segment_order"])
    op.create_index("ix_mm_segments_owner_workspace", "multimodal_segments", ["owner_id", "workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_mm_segments_owner_workspace", table_name="multimodal_segments")
    op.drop_index("ix_mm_segments_doc_order", table_name="multimodal_segments")
    op.drop_table("multimodal_segments")

    op.drop_index("ix_mm_assets_owner_workspace", table_name="multimodal_assets")
    op.drop_table("multimodal_assets")

    op.drop_index("ix_mm_content_doc_type", table_name="multimodal_content")
    op.drop_index("ix_mm_content_owner_workspace", table_name="multimodal_content")
    op.drop_table("multimodal_content")

    op.drop_index("ix_mm_jobs_doc_status", table_name="multimodal_processing_jobs")
    op.drop_index("ix_mm_jobs_owner_workspace", table_name="multimodal_processing_jobs")
    op.drop_table("multimodal_processing_jobs")
