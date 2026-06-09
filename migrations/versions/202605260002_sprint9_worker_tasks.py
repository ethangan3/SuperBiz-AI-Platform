"""sprint9 worker task orchestration

Revision ID: 202605260002
Revises: 202605260001
Create Date: 2026-05-26 14:00:00

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "202605260002"
down_revision: str | Sequence[str] | None = "202605260001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("worker_job_id", sa.String(length=128), nullable=True))
    op.add_column("tasks", sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tasks", sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tasks", sa.Column("timeout_seconds", sa.Integer(), nullable=True))

    op.add_column("aiops_diagnosis_tasks", sa.Column("progress", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("aiops_diagnosis_tasks", sa.Column("error_message", sa.Text(), nullable=True))
    op.add_column("aiops_diagnosis_tasks", sa.Column("worker_job_id", sa.String(length=128), nullable=True))
    op.add_column("aiops_diagnosis_tasks", sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("aiops_diagnosis_tasks", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("aiops_diagnosis_tasks", sa.Column("cancel_requested_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("aiops_diagnosis_tasks", sa.Column("timeout_seconds", sa.Integer(), nullable=True))

    op.create_table(
        "task_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("level", sa.String(length=32), nullable=False, server_default="info"),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_task_events_source"), "task_events", ["source"], unique=False)
    op.create_index(op.f("ix_task_events_task_id"), "task_events", ["task_id"], unique=False)

    op.create_table(
        "task_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("level", sa.String(length=32), nullable=False, server_default="info"),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_task_logs_source"), "task_logs", ["source"], unique=False)
    op.create_index(op.f("ix_task_logs_task_id"), "task_logs", ["task_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_task_logs_task_id"), table_name="task_logs")
    op.drop_index(op.f("ix_task_logs_source"), table_name="task_logs")
    op.drop_table("task_logs")

    op.drop_index(op.f("ix_task_events_task_id"), table_name="task_events")
    op.drop_index(op.f("ix_task_events_source"), table_name="task_events")
    op.drop_table("task_events")

    op.drop_column("aiops_diagnosis_tasks", "timeout_seconds")
    op.drop_column("aiops_diagnosis_tasks", "cancel_requested_at")
    op.drop_column("aiops_diagnosis_tasks", "started_at")
    op.drop_column("aiops_diagnosis_tasks", "queued_at")
    op.drop_column("aiops_diagnosis_tasks", "worker_job_id")
    op.drop_column("aiops_diagnosis_tasks", "error_message")
    op.drop_column("aiops_diagnosis_tasks", "progress")

    op.drop_column("tasks", "timeout_seconds")
    op.drop_column("tasks", "cancel_requested_at")
    op.drop_column("tasks", "queued_at")
    op.drop_column("tasks", "worker_job_id")
