"""Add Phase 12 AI reliability and evaluation framework tables.

Revision ID: 0010_ai_evaluation
Revises: 0009_realtime_events
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0010_ai_evaluation"
down_revision: Union[str, None] = "0009_realtime_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "evaluation_datasets",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("dataset_type", sa.String(length=64), nullable=False),
        sa.Column("latest_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_eval_datasets_owner_workspace", "evaluation_datasets", ["owner_id", "workspace_id"])

    op.create_table(
        "evaluation_dataset_versions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("dataset_id", sa.String(length=64), sa.ForeignKey("evaluation_datasets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("schema_version", sa.String(length=16), nullable=False, server_default="1.0"),
        sa.Column("records_json", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
        sa.Column("record_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_eval_ds_ver_unique", "evaluation_dataset_versions", ["dataset_id", "version"], unique=True)
    op.create_index("ix_eval_ds_ver_owner_ws", "evaluation_dataset_versions", ["owner_id", "workspace_id"])

    op.create_table(
        "evaluation_experiments",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("dataset_id", sa.String(length=64), sa.ForeignKey("evaluation_datasets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("evaluation_type", sa.String(length=64), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("provider", sa.String(length=64), nullable=False, server_default="deterministic"),
        sa.Column("model", sa.String(length=128), nullable=False, server_default="none"),
        sa.Column("prompt_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="created"),
        sa.Column("summary_metrics_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("total_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_eval_exp_owner_workspace", "evaluation_experiments", ["owner_id", "workspace_id"])

    op.create_table(
        "evaluation_results",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("experiment_id", sa.String(length=64), sa.ForeignKey("evaluation_experiments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), nullable=False),
        sa.Column("record_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
        sa.Column("input_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("output_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("metrics_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_eval_res_owner_workspace", "evaluation_results", ["owner_id", "workspace_id"])
    op.create_index("ix_eval_res_exp_idx", "evaluation_results", ["experiment_id", "record_index"])

    op.create_table(
        "evaluation_baselines",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("experiment_id", sa.String(length=64), sa.ForeignKey("evaluation_experiments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dataset_id", sa.String(length=64), nullable=False),
        sa.Column("dataset_version", sa.Integer(), nullable=False),
        sa.Column("metrics_snapshot_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_eval_base_owner_workspace", "evaluation_baselines", ["owner_id", "workspace_id"])

    op.create_table(
        "evaluation_regressions",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), nullable=False),
        sa.Column("baseline_id", sa.String(length=64), nullable=False),
        sa.Column("experiment_id", sa.String(length=64), nullable=False),
        sa.Column("metric_name", sa.String(length=128), nullable=False),
        sa.Column("baseline_value", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_value", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("delta", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("severity", sa.String(length=32), nullable=False, server_default="warning"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_eval_reg_owner_workspace", "evaluation_regressions", ["owner_id", "workspace_id"])

    op.create_table(
        "evaluation_reviews",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("result_id", sa.String(length=64), sa.ForeignKey("evaluation_results.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=64), nullable=False),
        sa.Column("reviewer_id", sa.String(length=128), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("corrected_label", sa.String(length=128), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_eval_rev_owner_workspace", "evaluation_reviews", ["owner_id", "workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_eval_rev_owner_workspace", table_name="evaluation_reviews")
    op.drop_table("evaluation_reviews")
    op.drop_index("ix_eval_reg_owner_workspace", table_name="evaluation_regressions")
    op.drop_table("evaluation_regressions")
    op.drop_index("ix_eval_base_owner_workspace", table_name="evaluation_baselines")
    op.drop_table("evaluation_baselines")
    op.drop_index("ix_eval_res_exp_idx", table_name="evaluation_results")
    op.drop_index("ix_eval_res_owner_workspace", table_name="evaluation_results")
    op.drop_table("evaluation_results")
    op.drop_index("ix_eval_exp_owner_workspace", table_name="evaluation_experiments")
    op.drop_table("evaluation_experiments")
    op.drop_index("ix_eval_ds_ver_owner_ws", table_name="evaluation_dataset_versions")
    op.drop_index("ix_eval_ds_ver_unique", table_name="evaluation_dataset_versions")
    op.drop_table("evaluation_dataset_versions")
    op.drop_index("ix_eval_datasets_owner_workspace", table_name="evaluation_datasets")
    op.drop_table("evaluation_datasets")
