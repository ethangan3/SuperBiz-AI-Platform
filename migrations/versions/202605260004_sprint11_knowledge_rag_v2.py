"""sprint11 knowledge rag v2

Revision ID: 202605260004
Revises: 202605260003
Create Date: 2026-05-26 20:30:00

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "202605260004"
down_revision: str | Sequence[str] | None = "202605260003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("department", sa.String(length=128), nullable=True))

    op.add_column("knowledge_bases", sa.Column("top_k", sa.Integer(), nullable=False, server_default="5"))
    op.add_column("knowledge_bases", sa.Column("chunk_size", sa.Integer(), nullable=False, server_default="800"))
    op.add_column("knowledge_bases", sa.Column("chunk_overlap", sa.Integer(), nullable=False, server_default="100"))
    op.add_column("knowledge_bases", sa.Column("reranker_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.add_column("knowledge_bases", sa.Column("reranker_provider", sa.String(length=32), nullable=False, server_default="local"))
    op.add_column("knowledge_bases", sa.Column("embedding_provider", sa.String(length=32), nullable=False, server_default="local"))
    op.add_column("knowledge_bases", sa.Column("embedding_model", sa.String(length=128), nullable=False, server_default="local-hashing"))

    op.add_column("documents", sa.Column("source_key", sa.String(length=255), nullable=True))
    op.add_column("documents", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("documents", sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.add_column("documents", sa.Column("version_note", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("supersedes_document_id", sa.String(length=36), nullable=True))
    op.execute("UPDATE documents SET source_key = file_name WHERE source_key IS NULL")
    op.alter_column("documents", "source_key", nullable=False)
    op.create_index(op.f("ix_documents_source_key"), "documents", ["source_key"], unique=False)
    op.create_foreign_key(
        op.f("fk_documents_supersedes_document_id_documents"),
        "documents",
        "documents",
        ["supersedes_document_id"],
        ["id"],
    )

    op.create_table(
        "knowledge_base_permissions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("knowledge_base_id", sa.String(length=36), nullable=False),
        sa.Column("subject_type", sa.String(length=32), nullable=False),
        sa.Column("subject_id", sa.String(length=128), nullable=False),
        sa.Column("access_level", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["knowledge_base_id"], ["knowledge_bases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("knowledge_base_id", "subject_type", "subject_id", name="uq_kb_permissions_subject"),
    )
    op.create_index(op.f("ix_knowledge_base_permissions_knowledge_base_id"), "knowledge_base_permissions", ["knowledge_base_id"], unique=False)

    op.create_table(
        "rag_eval_sets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("knowledge_base_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["knowledge_base_id"], ["knowledge_bases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_rag_eval_sets_knowledge_base_id"), "rag_eval_sets", ["knowledge_base_id"], unique=False)

    op.create_table(
        "rag_eval_cases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("eval_set_id", sa.String(length=36), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("expected_answer", sa.Text(), nullable=True),
        sa.Column("expected_sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("should_answer", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("tags", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["eval_set_id"], ["rag_eval_sets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_rag_eval_cases_eval_set_id"), "rag_eval_cases", ["eval_set_id"], unique=False)

    op.create_table(
        "rag_eval_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("eval_set_id", sa.String(length=36), nullable=False),
        sa.Column("knowledge_base_id", sa.String(length=36), nullable=False),
        sa.Column("task_id", sa.String(length=36), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_by", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"]),
        sa.ForeignKeyConstraint(["eval_set_id"], ["rag_eval_sets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["knowledge_base_id"], ["knowledge_bases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_rag_eval_runs_eval_set_id"), "rag_eval_runs", ["eval_set_id"], unique=False)
    op.create_index(op.f("ix_rag_eval_runs_knowledge_base_id"), "rag_eval_runs", ["knowledge_base_id"], unique=False)

    op.create_table(
        "rag_eval_results",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("run_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("retrieved_sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("passed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["rag_eval_cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["rag_eval_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_rag_eval_results_case_id"), "rag_eval_results", ["case_id"], unique=False)
    op.create_index(op.f("ix_rag_eval_results_run_id"), "rag_eval_results", ["run_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_rag_eval_results_run_id"), table_name="rag_eval_results")
    op.drop_index(op.f("ix_rag_eval_results_case_id"), table_name="rag_eval_results")
    op.drop_table("rag_eval_results")

    op.drop_index(op.f("ix_rag_eval_runs_knowledge_base_id"), table_name="rag_eval_runs")
    op.drop_index(op.f("ix_rag_eval_runs_eval_set_id"), table_name="rag_eval_runs")
    op.drop_table("rag_eval_runs")

    op.drop_index(op.f("ix_rag_eval_cases_eval_set_id"), table_name="rag_eval_cases")
    op.drop_table("rag_eval_cases")

    op.drop_index(op.f("ix_rag_eval_sets_knowledge_base_id"), table_name="rag_eval_sets")
    op.drop_table("rag_eval_sets")

    op.drop_index(op.f("ix_knowledge_base_permissions_knowledge_base_id"), table_name="knowledge_base_permissions")
    op.drop_table("knowledge_base_permissions")

    op.drop_constraint(op.f("fk_documents_supersedes_document_id_documents"), "documents", type_="foreignkey")
    op.drop_index(op.f("ix_documents_source_key"), table_name="documents")
    op.drop_column("documents", "supersedes_document_id")
    op.drop_column("documents", "version_note")
    op.drop_column("documents", "is_latest")
    op.drop_column("documents", "version")
    op.drop_column("documents", "source_key")

    op.drop_column("knowledge_bases", "embedding_model")
    op.drop_column("knowledge_bases", "embedding_provider")
    op.drop_column("knowledge_bases", "reranker_provider")
    op.drop_column("knowledge_bases", "reranker_enabled")
    op.drop_column("knowledge_bases", "chunk_overlap")
    op.drop_column("knowledge_bases", "chunk_size")
    op.drop_column("knowledge_bases", "top_k")

    op.drop_column("users", "department")
