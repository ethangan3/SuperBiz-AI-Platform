"""sprint6 mcp aiops

Revision ID: 202605250003
Revises: 202605250002
Create Date: 2026-05-25 17:35:00

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "202605250003"
down_revision: str | Sequence[str] | None = "202605250002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "mcp_servers",
        sa.Column(
            "connection_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column("mcp_servers", sa.Column("last_connected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("mcp_servers", sa.Column("last_error", sa.Text(), nullable=True))
    op.alter_column("mcp_servers", "connection_config", server_default=None)

    op.create_table(
        "aiops_diagnosis_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["task_id"], ["aiops_diagnosis_tasks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_aiops_diagnosis_events_task_id"),
        "aiops_diagnosis_events",
        ["task_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_aiops_diagnosis_events_event_type"),
        "aiops_diagnosis_events",
        ["event_type"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_aiops_diagnosis_events_event_type"), table_name="aiops_diagnosis_events")
    op.drop_index(op.f("ix_aiops_diagnosis_events_task_id"), table_name="aiops_diagnosis_events")
    op.drop_table("aiops_diagnosis_events")
    op.drop_column("mcp_servers", "last_error")
    op.drop_column("mcp_servers", "last_connected_at")
    op.drop_column("mcp_servers", "connection_config")
