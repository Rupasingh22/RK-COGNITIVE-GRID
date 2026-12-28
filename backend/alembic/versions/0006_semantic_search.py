"""Add Phase 8 semantic and hybrid search tables and full-text index.

Revision ID: 0006_semantic_search
Revises: 0005_knowledge_graph
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_semantic_search"
down_revision: Union[str, None] = "0005_knowledge_graph"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "embedding_jobs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("embedding_model", sa.String(length=128), nullable=False),
        sa.Column("embedding_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        sa.Column("vector_dimensions", sa.Integer(), nullable=False),
        sa.Column("collection_name", sa.String(length=128), nullable=False),
        sa.Column("total_chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("skipped_chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_chunks", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("execution_duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_embedding_jobs_document_id", "embedding_jobs", ["document_id"])
    op.create_index("ix_embedding_jobs_workspace_id", "embedding_jobs", ["workspace_id"])
    op.create_index("ix_embedding_jobs_owner_id", "embedding_jobs", ["owner_id"])
    op.create_index("ix_embedding_jobs_status", "embedding_jobs", ["status"])
    op.create_index("ix_emb_jobs_owner_workspace", "embedding_jobs", ["owner_id", "workspace_id"])
    op.create_index("ix_emb_jobs_doc_status", "embedding_jobs", ["document_id", "status"])

    op.create_table(
        "chunk_embedding_meta",
        sa.Column("chunk_id", sa.String(length=64), sa.ForeignKey("document_chunks.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("vector_id", sa.String(length=64), nullable=False),
        sa.Column("collection_name", sa.String(length=128), nullable=False),
        sa.Column("embedding_model", sa.String(length=128), nullable=False),
        sa.Column("embedding_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        sa.Column("vector_dimensions", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("synced_to_qdrant", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_chunk_embedding_meta_document_id", "chunk_embedding_meta", ["document_id"])
    op.create_index("ix_chunk_embedding_meta_workspace_id", "chunk_embedding_meta", ["workspace_id"])
    op.create_index("ix_chunk_embedding_meta_owner_id", "chunk_embedding_meta", ["owner_id"])
    op.create_index("ix_chunk_emb_owner_workspace", "chunk_embedding_meta", ["owner_id", "workspace_id"])
    op.create_index("ix_chunk_emb_doc_model", "chunk_embedding_meta", ["document_id", "embedding_model"])

    op.create_table(
        "search_events",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("query_text", sa.String(length=1024), nullable=False),
        sa.Column("search_method", sa.String(length=32), nullable=False),
        sa.Column("result_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("degraded_fallback", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ok"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("results_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("filters_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_search_events_workspace_id", "search_events", ["workspace_id"])
    op.create_index("ix_search_events_owner_id", "search_events", ["owner_id"])
    op.create_index("ix_search_events_owner_workspace", "search_events", ["owner_id", "workspace_id"])
    op.create_index("ix_search_events_method", "search_events", ["search_method"])

    # PostgreSQL GIN index for fast full-text search on semantic chunks
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_doc_chunks_content_fts "
        "ON document_chunks USING gin (to_tsvector('english', coalesce(heading, '') || ' ' || coalesce(content_text, '')))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_doc_chunks_content_fts")

    op.drop_index("ix_search_events_method", table_name="search_events")
    op.drop_index("ix_search_events_owner_workspace", table_name="search_events")
    op.drop_index("ix_search_events_owner_id", table_name="search_events")
    op.drop_index("ix_search_events_workspace_id", table_name="search_events")
    op.drop_table("search_events")

    op.drop_index("ix_chunk_emb_doc_model", table_name="chunk_embedding_meta")
    op.drop_index("ix_chunk_emb_owner_workspace", table_name="chunk_embedding_meta")
    op.drop_index("ix_chunk_embedding_meta_owner_id", table_name="chunk_embedding_meta")
    op.drop_index("ix_chunk_embedding_meta_workspace_id", table_name="chunk_embedding_meta")
    op.drop_index("ix_chunk_embedding_meta_document_id", table_name="chunk_embedding_meta")
    op.drop_table("chunk_embedding_meta")

    op.drop_index("ix_emb_jobs_doc_status", table_name="embedding_jobs")
    op.drop_index("ix_emb_jobs_owner_workspace", table_name="embedding_jobs")
    op.drop_index("ix_embedding_jobs_status", table_name="embedding_jobs")
    op.drop_index("ix_embedding_jobs_owner_id", table_name="embedding_jobs")
    op.drop_index("ix_embedding_jobs_workspace_id", table_name="embedding_jobs")
    op.drop_index("ix_embedding_jobs_document_id", table_name="embedding_jobs")
    op.drop_table("embedding_jobs")
