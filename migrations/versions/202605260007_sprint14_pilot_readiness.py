"""sprint14 pilot readiness indexes

Revision ID: 202605260007
Revises: 202605260006
Create Date: 2026-05-27 10:00:00

"""
from collections.abc import Sequence

from alembic import op


revision: str = "202605260007"
down_revision: str | Sequence[str] | None = "202605260006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_tasks_type_status_created_at", "tasks", ["task_type", "status", "created_at"], unique=False)
    op.create_index(
        "ix_aiops_diagnosis_tasks_status_created_at",
        "aiops_diagnosis_tasks",
        ["status", "created_at"],
        unique=False,
    )
    op.create_index("ix_incidents_status_severity_created_at", "incidents", ["status", "severity", "created_at"], unique=False)
    op.create_index("ix_audit_logs_created_action_resource", "audit_logs", ["created_at", "action", "resource_type"], unique=False)
    op.create_index(
        "ix_tool_call_logs_created_status_tool",
        "tool_call_logs",
        ["created_at", "status", "tool_name"],
        unique=False,
    )
    op.create_index("ix_agent_runs_agent_status_created", "agent_runs", ["agent_id", "status", "created_at"], unique=False)
    op.create_index(
        "ix_documents_kb_latest_created",
        "documents",
        ["knowledge_base_id", "is_latest", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_documents_kb_latest_created", table_name="documents")
    op.drop_index("ix_agent_runs_agent_status_created", table_name="agent_runs")
    op.drop_index("ix_tool_call_logs_created_status_tool", table_name="tool_call_logs")
    op.drop_index("ix_audit_logs_created_action_resource", table_name="audit_logs")
    op.drop_index("ix_incidents_status_severity_created_at", table_name="incidents")
    op.drop_index("ix_aiops_diagnosis_tasks_status_created_at", table_name="aiops_diagnosis_tasks")
    op.drop_index("ix_tasks_type_status_created_at", table_name="tasks")
