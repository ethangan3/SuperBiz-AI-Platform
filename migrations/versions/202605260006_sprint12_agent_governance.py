"""sprint12 agent governance and eval

Revision ID: 202605260006
Revises: 202605260005
Create Date: 2026-05-26 23:20:00

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "202605260006"
down_revision: str | Sequence[str] | None = "202605260005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agents",
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False, server_default="published"),
    )
    op.create_index(op.f("ix_agents_lifecycle_status"), "agents", ["lifecycle_status"], unique=False)

    op.create_table(
        "agent_prompt_versions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("agent_id", sa.String(length=36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("model_config", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("change_note", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_id", "version", name="uq_agent_prompt_versions_agent_version"),
    )
    op.create_index(op.f("ix_agent_prompt_versions_agent_id"), "agent_prompt_versions", ["agent_id"], unique=False)

    op.add_column("agent_runs", sa.Column("prompt_version_id", sa.String(length=36), nullable=True))
    op.add_column("agent_runs", sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("agent_runs", sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("agent_runs", sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("agent_runs", sa.Column("estimated_cost", sa.Float(), nullable=False, server_default="0"))
    op.add_column("agent_runs", sa.Column("tool_call_count", sa.Integer(), nullable=False, server_default="0"))
    op.create_foreign_key(
        "fk_agent_runs_prompt_version_id",
        "agent_runs",
        "agent_prompt_versions",
        ["prompt_version_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "agent_eval_sets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("agent_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_eval_sets_agent_id"), "agent_eval_sets", ["agent_id"], unique=False)

    op.create_table(
        "agent_eval_cases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("eval_set_id", sa.String(length=36), nullable=False),
        sa.Column("input", sa.Text(), nullable=False),
        sa.Column("expected_output", sa.Text(), nullable=True),
        sa.Column("expected_sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("should_call_tools", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("tags", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["eval_set_id"], ["agent_eval_sets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_eval_cases_eval_set_id"), "agent_eval_cases", ["eval_set_id"], unique=False)

    op.create_table(
        "agent_eval_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("eval_set_id", sa.String(length=36), nullable=False),
        sa.Column("agent_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("summary", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["agent_id"], ["agents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["eval_set_id"], ["agent_eval_sets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_eval_runs_agent_id"), "agent_eval_runs", ["agent_id"], unique=False)
    op.create_index(op.f("ix_agent_eval_runs_eval_set_id"), "agent_eval_runs", ["eval_set_id"], unique=False)
    op.create_index(op.f("ix_agent_eval_runs_status"), "agent_eval_runs", ["status"], unique=False)

    op.create_table(
        "agent_eval_results",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("actual_output", sa.Text(), nullable=True),
        sa.Column("sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("tool_calls", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("passed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["agent_eval_cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["agent_eval_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_eval_results_case_id"), "agent_eval_results", ["case_id"], unique=False)
    op.create_index(op.f("ix_agent_eval_results_run_id"), "agent_eval_results", ["run_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_eval_results_run_id"), table_name="agent_eval_results")
    op.drop_index(op.f("ix_agent_eval_results_case_id"), table_name="agent_eval_results")
    op.drop_table("agent_eval_results")

    op.drop_index(op.f("ix_agent_eval_runs_status"), table_name="agent_eval_runs")
    op.drop_index(op.f("ix_agent_eval_runs_eval_set_id"), table_name="agent_eval_runs")
    op.drop_index(op.f("ix_agent_eval_runs_agent_id"), table_name="agent_eval_runs")
    op.drop_table("agent_eval_runs")

    op.drop_index(op.f("ix_agent_eval_cases_eval_set_id"), table_name="agent_eval_cases")
    op.drop_table("agent_eval_cases")

    op.drop_index(op.f("ix_agent_eval_sets_agent_id"), table_name="agent_eval_sets")
    op.drop_table("agent_eval_sets")

    op.drop_constraint("fk_agent_runs_prompt_version_id", "agent_runs", type_="foreignkey")
    op.drop_column("agent_runs", "tool_call_count")
    op.drop_column("agent_runs", "estimated_cost")
    op.drop_column("agent_runs", "total_tokens")
    op.drop_column("agent_runs", "output_tokens")
    op.drop_column("agent_runs", "input_tokens")
    op.drop_column("agent_runs", "prompt_version_id")

    op.drop_index(op.f("ix_agent_prompt_versions_agent_id"), table_name="agent_prompt_versions")
    op.drop_table("agent_prompt_versions")

    op.drop_index(op.f("ix_agents_lifecycle_status"), table_name="agents")
    op.drop_column("agents", "lifecycle_status")
