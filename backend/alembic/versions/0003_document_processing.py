"""Add Phase 5 document processing, sections, and chunks tables.

Revision ID: 0003_document_processing
Revises: 0002_ingestion_engine
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_document_processing"
down_revision: Union[str, None] = "0002_ingestion_engine"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "document_processing_runs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("file_format", sa.String(length=16), nullable=True),
        sa.Column("processor_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        sa.Column("title", sa.String(length=512), nullable=True),
        sa.Column("author", sa.String(length=256), nullable=True),
        sa.Column("subject", sa.String(length=512), nullable=True),
        sa.Column("language", sa.String(length=32), nullable=True),
        sa.Column("source_created_at", sa.String(length=64), nullable=True),
        sa.Column("source_modified_at", sa.String(length=64), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("word_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("char_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("paragraph_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("table_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sheet_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("section_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ocr_required", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_empty_content", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("warnings_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("stats_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("raw_artifact_path", sa.String(length=1024), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("processing_duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_document_processing_runs_document_id", "document_processing_runs", ["document_id"])
    op.create_index("ix_document_processing_runs_workspace_id", "document_processing_runs", ["workspace_id"])
    op.create_index("ix_document_processing_runs_owner_id", "document_processing_runs", ["owner_id"])
    op.create_index("ix_document_processing_runs_status", "document_processing_runs", ["status"])
    op.create_index("ix_doc_proc_owner_workspace", "document_processing_runs", ["owner_id", "workspace_id"])

    op.create_table(
        "document_sections",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("processing_run_id", sa.String(length=64), sa.ForeignKey("document_processing_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("section_order", sa.Integer(), nullable=False),
        sa.Column("section_type", sa.String(length=32), nullable=False),
        sa.Column("heading", sa.String(length=512), nullable=True),
        sa.Column("level", sa.Integer(), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("sheet_name", sa.String(length=255), nullable=True),
        sa.Column("row_start", sa.Integer(), nullable=True),
        sa.Column("row_end", sa.Integer(), nullable=True),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("structured_json", sa.JSON(), nullable=True),
        sa.Column("char_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("word_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_document_sections_processing_run_id", "document_sections", ["processing_run_id"])
    op.create_index("ix_document_sections_document_id", "document_sections", ["document_id"])
    op.create_index("ix_document_sections_workspace_id", "document_sections", ["workspace_id"])
    op.create_index("ix_document_sections_owner_id", "document_sections", ["owner_id"])
    op.create_index("ix_document_sections_section_type", "document_sections", ["section_type"])
    op.create_index("ix_doc_sections_doc_order", "document_sections", ["document_id", "section_order"])
    op.create_index("ix_doc_sections_owner_workspace", "document_sections", ["owner_id", "workspace_id"])

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("processing_run_id", sa.String(length=64), sa.ForeignKey("document_processing_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_type", sa.String(length=32), nullable=False, server_default="text"),
        sa.Column("heading", sa.String(length=512), nullable=True),
        sa.Column("content_text", sa.Text(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("word_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("sheet_name", sa.String(length=255), nullable=True),
        sa.Column("row_start", sa.Integer(), nullable=True),
        sa.Column("row_end", sa.Integer(), nullable=True),
        sa.Column("section_ids_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("provenance_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_document_chunks_processing_run_id", "document_chunks", ["processing_run_id"])
    op.create_index("ix_document_chunks_document_id", "document_chunks", ["document_id"])
    op.create_index("ix_document_chunks_workspace_id", "document_chunks", ["workspace_id"])
    op.create_index("ix_document_chunks_owner_id", "document_chunks", ["owner_id"])
    op.create_index("ix_doc_chunks_doc_index", "document_chunks", ["document_id", "chunk_index"])
    op.create_index("ix_doc_chunks_owner_workspace", "document_chunks", ["owner_id", "workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_doc_chunks_owner_workspace", table_name="document_chunks")
    op.drop_index("ix_doc_chunks_doc_index", table_name="document_chunks")
    op.drop_index("ix_document_chunks_owner_id", table_name="document_chunks")
    op.drop_index("ix_document_chunks_workspace_id", table_name="document_chunks")
    op.drop_index("ix_document_chunks_document_id", table_name="document_chunks")
    op.drop_index("ix_document_chunks_processing_run_id", table_name="document_chunks")
    op.drop_table("document_chunks")

    op.drop_index("ix_doc_sections_owner_workspace", table_name="document_sections")
    op.drop_index("ix_doc_sections_doc_order", table_name="document_sections")
    op.drop_index("ix_document_sections_section_type", table_name="document_sections")
    op.drop_index("ix_document_sections_owner_id", table_name="document_sections")
    op.drop_index("ix_document_sections_workspace_id", table_name="document_sections")
    op.drop_index("ix_document_sections_document_id", table_name="document_sections")
    op.drop_index("ix_document_sections_processing_run_id", table_name="document_sections")
    op.drop_table("document_sections")

    op.drop_index("ix_doc_proc_owner_workspace", table_name="document_processing_runs")
    op.drop_index("ix_document_processing_runs_status", table_name="document_processing_runs")
    op.drop_index("ix_document_processing_runs_owner_id", table_name="document_processing_runs")
    op.drop_index("ix_document_processing_runs_workspace_id", table_name="document_processing_runs")
    op.drop_index("ix_document_processing_runs_document_id", table_name="document_processing_runs")
    op.drop_table("document_processing_runs")