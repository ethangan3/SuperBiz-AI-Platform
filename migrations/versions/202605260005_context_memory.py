"""context engineering and memory

Revision ID: 202605260005
Revises: 202605260004
Create Date: 2026-05-26 22:30:00

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "202605260005"
down_revision: str | Sequence[str] | None = "202605260004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("chat_sessions", sa.Column("summary", sa.Text(), nullable=True))
    op.add_column("chat_sessions", sa.Column("summary_updated_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "agent_memories",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=True),
        sa.Column("scope", sa.String(length=32), nullable=False, server_default="user"),
        sa.Column("memory_type", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("memory_metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="system"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.7"),
        sa.Column("importance", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("access_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["chat_sessions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_memories_memory_type"), "agent_memories", ["memory_type"], unique=False)
    op.create_index(op.f("ix_agent_memories_scope"), "agent_memories", ["scope"], unique=False)
    op.create_index(op.f("ix_agent_memories_user_id"), "agent_memories", ["user_id"], unique=False)

    op.create_table(
        "agent_task_states",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("task_type", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="created"),
        sa.Column("slots", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("steps", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("tool_results", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["chat_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_agent_task_states_session_id"), "agent_task_states", ["session_id"], unique=False)
    op.create_index(op.f("ix_agent_task_states_status"), "agent_task_states", ["status"], unique=False)
    op.create_index(op.f("ix_agent_task_states_task_type"), "agent_task_states", ["task_type"], unique=False)
    op.create_index(op.f("ix_agent_task_states_user_id"), "agent_task_states", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_task_states_user_id"), table_name="agent_task_states")
    op.drop_index(op.f("ix_agent_task_states_task_type"), table_name="agent_task_states")
    op.drop_index(op.f("ix_agent_task_states_status"), table_name="agent_task_states")
    op.drop_index(op.f("ix_agent_task_states_session_id"), table_name="agent_task_states")
    op.drop_table("agent_task_states")

    op.drop_index(op.f("ix_agent_memories_user_id"), table_name="agent_memories")
    op.drop_index(op.f("ix_agent_memories_scope"), table_name="agent_memories")
    op.drop_index(op.f("ix_agent_memories_memory_type"), table_name="agent_memories")
    op.drop_table("agent_memories")

    op.drop_column("chat_sessions", "summary_updated_at")
    op.drop_column("chat_sessions", "summary")
