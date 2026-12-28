"""Add Phase 7 knowledge graph tables.

Revision ID: 0005_knowledge_graph
Revises: 0004_distributed_processing
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_knowledge_graph"
down_revision: Union[str, None] = "0004_distributed_processing"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "kg_build_jobs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("document_id", sa.String(length=64), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("celery_task_id", sa.String(length=128), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("stage", sa.String(length=64), nullable=False, server_default="queued"),
        sa.Column("neo4j_synced", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("entity_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("relationship_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("merged_entity_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ambiguous_candidates_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("execution_duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_kg_build_jobs_document_id", "kg_build_jobs", ["document_id"])
    op.create_index("ix_kg_build_jobs_workspace_id", "kg_build_jobs", ["workspace_id"])
    op.create_index("ix_kg_build_jobs_owner_id", "kg_build_jobs", ["owner_id"])
    op.create_index("ix_kg_build_jobs_status", "kg_build_jobs", ["status"])
    op.create_index("ix_kg_jobs_owner_workspace", "kg_build_jobs", ["owner_id", "workspace_id"])
    op.create_index("ix_kg_jobs_doc_status", "kg_build_jobs", ["document_id", "status"])

    op.create_table(
        "kg_entities",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("canonical_name", sa.String(length=256), nullable=False),
        sa.Column("normalized_name", sa.String(length=256), nullable=False),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("aliases_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("source_doc_ids_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("source_chunk_ids_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("mention_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("degree", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("merged_into_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_kg_entities_workspace_id", "kg_entities", ["workspace_id"])
    op.create_index("ix_kg_entities_owner_id", "kg_entities", ["owner_id"])
    op.create_index("ix_kg_entities_normalized_name", "kg_entities", ["normalized_name"])
    op.create_index("ix_kg_entities_entity_type", "kg_entities", ["entity_type"])
    op.create_index("ix_kg_entities_status", "kg_entities", ["status"])
    op.create_index("ix_kg_entities_owner_workspace", "kg_entities", ["owner_id", "workspace_id"])
    op.create_index("ix_kg_entities_norm_type", "kg_entities", ["owner_id", "workspace_id", "normalized_name", "entity_type"])

    op.create_table(
        "kg_relationships",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("source_entity_id", sa.String(length=64), sa.ForeignKey("kg_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_entity_id", sa.String(length=64), sa.ForeignKey("kg_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relation_type", sa.String(length=64), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=False, server_default="70"),
        sa.Column("evidence_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("evidence_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_kg_relationships_workspace_id", "kg_relationships", ["workspace_id"])
    op.create_index("ix_kg_relationships_owner_id", "kg_relationships", ["owner_id"])
    op.create_index("ix_kg_relationships_source_entity_id", "kg_relationships", ["source_entity_id"])
    op.create_index("ix_kg_relationships_target_entity_id", "kg_relationships", ["target_entity_id"])
    op.create_index("ix_kg_relationships_relation_type", "kg_relationships", ["relation_type"])
    op.create_index("ix_kg_rels_owner_workspace", "kg_relationships", ["owner_id", "workspace_id"])
    op.create_index("ix_kg_rels_src_tgt_type", "kg_relationships", ["source_entity_id", "target_entity_id", "relation_type"])

    op.create_table(
        "kg_entity_merges",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("source_entity_id", sa.String(length=64), nullable=False),
        sa.Column("target_entity_id", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("aliases_moved_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_kg_entity_merges_workspace_id", "kg_entity_merges", ["workspace_id"])
    op.create_index("ix_kg_entity_merges_owner_id", "kg_entity_merges", ["owner_id"])
    op.create_index("ix_kg_merges_owner_workspace", "kg_entity_merges", ["owner_id", "workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_kg_merges_owner_workspace", table_name="kg_entity_merges")
    op.drop_index("ix_kg_entity_merges_owner_id", table_name="kg_entity_merges")
    op.drop_index("ix_kg_entity_merges_workspace_id", table_name="kg_entity_merges")
    op.drop_table("kg_entity_merges")

    op.drop_index("ix_kg_rels_src_tgt_type", table_name="kg_relationships")
    op.drop_index("ix_kg_rels_owner_workspace", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_relation_type", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_target_entity_id", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_source_entity_id", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_owner_id", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_workspace_id", table_name="kg_relationships")
    op.drop_table("kg_relationships")

    op.drop_index("ix_kg_entities_norm_type", table_name="kg_entities")
    op.drop_index("ix_kg_entities_owner_workspace", table_name="kg_entities")
    op.drop_index("ix_kg_entities_status", table_name="kg_entities")
    op.drop_index("ix_kg_entities_entity_type", table_name="kg_entities")
    op.drop_index("ix_kg_entities_normalized_name", table_name="kg_entities")
    op.drop_index("ix_kg_entities_owner_id", table_name="kg_entities")
    op.drop_index("ix_kg_entities_workspace_id", table_name="kg_entities")
    op.drop_table("kg_entities")

    op.drop_index("ix_kg_jobs_doc_status", table_name="kg_build_jobs")
    op.drop_index("ix_kg_jobs_owner_workspace", table_name="kg_build_jobs")
    op.drop_index("ix_kg_build_jobs_status", table_name="kg_build_jobs")
    op.drop_index("ix_kg_build_jobs_owner_id", table_name="kg_build_jobs")
    op.drop_index("ix_kg_build_jobs_workspace_id", table_name="kg_build_jobs")
    op.drop_index("ix_kg_build_jobs_document_id", table_name="kg_build_jobs")
    op.drop_table("kg_build_jobs")