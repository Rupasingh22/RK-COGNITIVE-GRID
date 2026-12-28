"""Add Phase 4 data_sources, ingestion_jobs, and document ingestion columns.

Revision ID: 0002_ingestion_engine
Revises: 0001_initial_storage
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_ingestion_engine"
down_revision: Union[str, None] = "0001_initial_storage"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "data_sources",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.String(length=64),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False, server_default="file_upload"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("config_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_data_sources_workspace_id", "data_sources", ["workspace_id"])
    op.create_index("ix_data_sources_owner_id", "data_sources", ["owner_id"])
    op.create_index("ix_data_sources_source_type", "data_sources", ["source_type"])
    op.create_index("ix_data_sources_status", "data_sources", ["status"])
    op.create_index("ix_data_sources_owner_workspace", "data_sources", ["owner_id", "workspace_id"])

    op.add_column("documents", sa.Column("source_id", sa.String(length=64), nullable=True))
    op.add_column("documents", sa.Column("file_format", sa.String(length=16), nullable=True))
    op.add_column("documents", sa.Column("latest_job_id", sa.String(length=64), nullable=True))
    op.add_column("documents", sa.Column("metadata_json", sa.JSON(), nullable=True))
    op.create_foreign_key(
        "fk_documents_source_id_data_sources",
        "documents",
        "data_sources",
        ["source_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_documents_source_id", "documents", ["source_id"])
    op.create_index("ix_documents_file_format", "documents", ["file_format"])
    op.create_index("ix_documents_latest_job_id", "documents", ["latest_job_id"])
    op.create_index(
        "ix_documents_owner_workspace_checksum",
        "documents",
        ["owner_id", "workspace_id", "checksum_sha256"],
    )

    op.create_table(
        "ingestion_jobs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.String(length=64),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column(
            "document_id",
            sa.String(length=64),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "source_id",
            sa.String(length=64),
            sa.ForeignKey("data_sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("original_filename", sa.String(length=512), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("stage", sa.String(length=64), nullable=False, server_default="received"),
        sa.Column("is_duplicate", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_ingestion_jobs_workspace_id", "ingestion_jobs", ["workspace_id"])
    op.create_index("ix_ingestion_jobs_owner_id", "ingestion_jobs", ["owner_id"])
    op.create_index("ix_ingestion_jobs_document_id", "ingestion_jobs", ["document_id"])
    op.create_index("ix_ingestion_jobs_source_id", "ingestion_jobs", ["source_id"])
    op.create_index("ix_ingestion_jobs_status", "ingestion_jobs", ["status"])
    op.create_index("ix_ingestion_jobs_owner_workspace", "ingestion_jobs", ["owner_id", "workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_ingestion_jobs_owner_workspace", table_name="ingestion_jobs")
    op.drop_index("ix_ingestion_jobs_status", table_name="ingestion_jobs")
    op.drop_index("ix_ingestion_jobs_source_id", table_name="ingestion_jobs")
    op.drop_index("ix_ingestion_jobs_document_id", table_name="ingestion_jobs")
    op.drop_index("ix_ingestion_jobs_owner_id", table_name="ingestion_jobs")
    op.drop_index("ix_ingestion_jobs_workspace_id", table_name="ingestion_jobs")
    op.drop_table("ingestion_jobs")

    op.drop_index("ix_documents_owner_workspace_checksum", table_name="documents")
    op.drop_index("ix_documents_latest_job_id", table_name="documents")
    op.drop_index("ix_documents_file_format", table_name="documents")
    op.drop_index("ix_documents_source_id", table_name="documents")
    op.drop_constraint("fk_documents_source_id_data_sources", "documents", type_="foreignkey")
    op.drop_column("documents", "metadata_json")
    op.drop_column("documents", "latest_job_id")
    op.drop_column("documents", "file_format")
    op.drop_column("documents", "source_id")

    op.drop_index("ix_data_sources_owner_workspace", table_name="data_sources")
    op.drop_index("ix_data_sources_status", table_name="data_sources")
    op.drop_index("ix_data_sources_source_type", table_name="data_sources")
    op.drop_index("ix_data_sources_owner_id", table_name="data_sources")
    op.drop_index("ix_data_sources_workspace_id", table_name="data_sources")
    op.drop_table("data_sources")