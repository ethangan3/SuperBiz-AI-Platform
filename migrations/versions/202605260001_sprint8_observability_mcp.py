"""sprint8 observability mcp

Revision ID: 202605260001
Revises: 202605250003
Create Date: 2026-05-26 10:00:00

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "202605260001"
down_revision: str | Sequence[str] | None = "202605250003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("aiops_diagnosis_tasks", sa.Column("cluster", sa.String(length=128), nullable=True))
    op.add_column("aiops_diagnosis_tasks", sa.Column("namespace", sa.String(length=128), nullable=True))


def downgrade() -> None:
    op.drop_column("aiops_diagnosis_tasks", "namespace")
    op.drop_column("aiops_diagnosis_tasks", "cluster")
