"""Add Phase 9 RAG conversations, messages, and execution observability tables.

Revision ID: 0007_rag_engine
Revises: 0006_semantic_search
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_rag_engine"
down_revision: Union[str, None] = "0006_semantic_search"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "rag_conversations",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=256), nullable=False, server_default="New Conversation"),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_rag_conversations_workspace_id", "rag_conversations", ["workspace_id"])
    op.create_index("ix_rag_conversations_owner_id", "rag_conversations", ["owner_id"])
    op.create_index("ix_rag_conv_owner_workspace", "rag_conversations", ["owner_id", "workspace_id"])

    op.create_table(
        "rag_messages",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("conversation_id", sa.String(length=64), sa.ForeignKey("rag_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("execution_id", sa.String(length=64), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_rag_messages_conversation_id", "rag_messages", ["conversation_id"])
    op.create_index("ix_rag_messages_workspace_id", "rag_messages", ["workspace_id"])
    op.create_index("ix_rag_messages_owner_id", "rag_messages", ["owner_id"])
    op.create_index("ix_rag_messages_execution_id", "rag_messages", ["execution_id"])
    op.create_index("ix_rag_msg_conv_created", "rag_messages", ["conversation_id", "created_at"])
    op.create_index("ix_rag_msg_owner_workspace", "rag_messages", ["owner_id", "workspace_id"])

    op.create_table(
        "rag_executions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("conversation_id", sa.String(length=64), sa.ForeignKey("rag_conversations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False, server_default=""),
        sa.Column("answer_status", sa.String(length=32), nullable=False, server_default="answered"),
        sa.Column("evidence_strength", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("retrieval_strategy", sa.String(length=32), nullable=False, server_default="hybrid"),
        sa.Column("llm_provider", sa.String(length=64), nullable=False, server_default="none"),
        sa.Column("llm_model", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("prompt_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        sa.Column("retrieved_doc_ids_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("retrieved_chunk_ids_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("citations_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("retrieval_details_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("warnings_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("conflicts_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("candidate_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("selected_context_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("citation_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("context_tokens_est", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("generation_tokens_est", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retrieval_duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reranking_duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("generation_duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("feedback_rating", sa.Integer(), nullable=True),
        sa.Column("feedback_note", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_rag_executions_conversation_id", "rag_executions", ["conversation_id"])
    op.create_index("ix_rag_executions_workspace_id", "rag_executions", ["workspace_id"])
    op.create_index("ix_rag_executions_owner_id", "rag_executions", ["owner_id"])
    op.create_index("ix_rag_exec_owner_workspace", "rag_executions", ["owner_id", "workspace_id"])
    op.create_index("ix_rag_exec_status", "rag_executions", ["answer_status"])


def downgrade() -> None:
    op.drop_index("ix_rag_exec_status", table_name="rag_executions")
    op.drop_index("ix_rag_exec_owner_workspace", table_name="rag_executions")
    op.drop_index("ix_rag_executions_owner_id", table_name="rag_executions")
    op.drop_index("ix_rag_executions_workspace_id", table_name="rag_executions")
    op.drop_index("ix_rag_executions_conversation_id", table_name="rag_executions")
    op.drop_table("rag_executions")

    op.drop_index("ix_rag_msg_owner_workspace", table_name="rag_messages")
    op.drop_index("ix_rag_msg_conv_created", table_name="rag_messages")
    op.drop_index("ix_rag_messages_execution_id", table_name="rag_messages")
    op.drop_index("ix_rag_messages_owner_id", table_name="rag_messages")
    op.drop_index("ix_rag_messages_workspace_id", table_name="rag_messages")
    op.drop_index("ix_rag_messages_conversation_id", "rag_messages")
    op.drop_table("rag_messages")

    op.drop_index("ix_rag_conv_owner_workspace", table_name="rag_conversations")
    op.drop_index("ix_rag_conversations_owner_id", table_name="rag_conversations")
    op.drop_index("ix_rag_conversations_workspace_id", "rag_conversations")
    op.drop_table("rag_conversations")
