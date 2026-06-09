"""context memory v2

Revision ID: 202605270001
Revises: 202605260007
Create Date: 2026-05-27 10:00:00

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "202605270001"
down_revision: str | Sequence[str] | None = "202605260007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_memories",
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
    )
    op.add_column("agent_memories", sa.Column("reason", sa.Text(), nullable=True))
    op.add_column(
        "agent_memories",
        sa.Column("needs_confirmation", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("agent_memories", sa.Column("source_message_id", sa.String(length=36), nullable=True))
    op.add_column("agent_memories", sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("agent_memories", sa.Column("embedding_status", sa.String(length=32), nullable=True))
    op.add_column("agent_memories", sa.Column("embedding_model", sa.String(length=128), nullable=True))
    op.add_column("agent_memories", sa.Column("embedding_updated_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_agent_memories_source_message_id",
        "agent_memories",
        "chat_messages",
        ["source_message_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_agent_memories_status", "agent_memories", ["status"], unique=False)
    op.create_index(
        "ix_agent_memories_user_status_type",
        "agent_memories",
        ["user_id", "status", "memory_type"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_agent_memories_user_status_type", table_name="agent_memories")
    op.drop_index("ix_agent_memories_status", table_name="agent_memories")
    op.drop_constraint("fk_agent_memories_source_message_id", "agent_memories", type_="foreignkey")
    op.drop_column("agent_memories", "embedding_updated_at")
    op.drop_column("agent_memories", "embedding_model")
    op.drop_column("agent_memories", "embedding_status")
    op.drop_column("agent_memories", "last_accessed_at")
    op.drop_column("agent_memories", "source_message_id")
    op.drop_column("agent_memories", "needs_confirmation")
    op.drop_column("agent_memories", "reason")
    op.drop_column("agent_memories", "status")
