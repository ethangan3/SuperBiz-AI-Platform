from __future__ import annotations

from backend.app.context.budget_manager import ContextBudgetManager, context_budget_manager
from backend.app.context.prompt_builder import (
    build_system_prompt_with_context,
    render_available_tools,
    render_doc,
    render_memory,
    render_task_state,
    render_tool_results,
)
from backend.app.context.schemas import ContextAssemblyResult, RequestContext


class ContextAssembler:
    """Assemble LLM messages from engineered context parts."""

    def __init__(self, budget_manager: ContextBudgetManager | None = None) -> None:
        self.budget_manager = budget_manager or context_budget_manager

    def assemble(self, context: RequestContext) -> ContextAssemblyResult:
        """Return OpenAI-style messages with a system message and fitted conversation context."""
        budget = context.budget
        selected_memories = self.budget_manager.fit_items_by_budget(
            context.retrieved_memories,
            budget.memories,
            render=render_memory,
            sort_key=lambda item: item.score,
        )
        selected_docs = self.budget_manager.fit_items_by_budget(
            context.retrieved_docs,
            budget.retrieved_docs,
            render=render_doc,
            sort_key=lambda item: float(item.get("score") or 0),
        )
        selected_memory_id_set = {item.memory_id for item in selected_memories}
        selected_doc_ids = {doc_identifier(item) for item in selected_docs}

        sections = {
            "Task State": self.budget_manager.truncate_text(render_task_state(context.task_state), budget.task_state),
            "Relevant User Memories": "\n".join(render_memory(item) for item in selected_memories),
            "Retrieved Documents": "\n".join(render_doc(item) for item in selected_docs),
            "Session Summary": self.budget_manager.truncate_text(context.session_summary or "", 2000),
            "Compressed Tool Results": self.budget_manager.truncate_text(
                render_tool_results(context.tool_results),
                budget.tool_results,
            ),
            "Available Tools": self.budget_manager.truncate_text(render_available_tools(context.available_tools), 2000),
        }
        system_prompt = self.budget_manager.truncate_text(
            build_system_prompt_with_context(context, sections),
            budget.system_prompt + budget.task_state + budget.memories + budget.retrieved_docs + budget.tool_results,
        )

        recent_messages = []
        trimmed_recent_messages = []
        used_recent_chars = 0
        for message in context.recent_messages:
            size = len(message.content)
            if used_recent_chars + size > budget.recent_messages:
                trimmed_recent_messages.append(
                    {
                        "role": message.role,
                        "size": size,
                        "reason": "recent_messages budget exceeded",
                    }
                )
                continue
            recent_messages.append({"role": message.role, "content": message.content})
            used_recent_chars += size

        current_query = self.budget_manager.truncate_text(context.query, budget.current_query)
        messages = [{"role": "system", "content": system_prompt}, *recent_messages, {"role": "user", "content": current_query}]
        report = self.budget_manager.build_budget_report(
            {
                "system_prompt": system_prompt,
                "recent_messages": recent_messages,
                "current_query": current_query,
                "memories": [item.model_dump(mode="json") for item in selected_memories],
                "retrieved_docs": selected_docs,
                "tool_results": context.tool_results,
            },
            {
                "system_prompt": budget.system_prompt,
                "recent_messages": budget.recent_messages,
                "current_query": budget.current_query,
                "memories": budget.memories,
                "retrieved_docs": budget.retrieved_docs,
                "tool_results": budget.tool_results,
            },
        )
        return ContextAssemblyResult(
            messages=messages,
            budget_report=report,
            included={
                "memory_ids": [item.memory_id for item in selected_memories],
                "doc_count": len(selected_docs),
                "doc_ids": [item for item in selected_doc_ids if item],
                "recent_message_count": len(recent_messages),
                "has_task_state": context.task_state is not None,
                "has_session_summary": bool(context.session_summary),
                "context_policy": context.context_policy.model_dump() if context.context_policy else None,
            },
            selected_memories=[serialize_selected_memory(item) for item in selected_memories],
            selected_docs=[serialize_selected_doc(item) for item in selected_docs],
            trimmed_sections={
                "memories": [
                    {
                        "memory_id": item.memory_id,
                        "reason": "memory budget exceeded or lower score than selected items",
                    }
                    for item in context.retrieved_memories
                    if item.memory_id not in selected_memory_id_set
                ],
                "retrieved_docs": [
                    {
                        "doc_id": doc_identifier(item),
                        "reason": "retrieved_docs budget exceeded or lower score than selected items",
                    }
                    for item in context.retrieved_docs
                    if doc_identifier(item) not in selected_doc_ids
                ],
                "recent_messages": trimmed_recent_messages,
            },
        )


context_assembler = ContextAssembler()


def doc_identifier(doc: dict) -> str:
    """Return a stable-ish document/chunk id for context debug output."""
    return str(doc.get("chunk_id") or doc.get("document_id") or doc.get("id") or "")


def serialize_selected_memory(memory) -> dict:
    """Return compact memory debug data without exposing oversized content."""
    return {
        "memory_id": memory.memory_id,
        "memory_type": memory.memory_type,
        "score": memory.score,
        "score_breakdown": memory.score_breakdown or memory.metadata.get("score_breakdown"),
        "match_reason": memory.match_reason or memory.metadata.get("match_reason"),
        "summary": memory.summary or memory.content[:240],
        "status": memory.status,
        "reason": memory.reason,
        "source": memory.source,
    }


def serialize_selected_doc(doc: dict) -> dict:
    """Return compact document debug data for context preview."""
    return {
        "doc_id": doc_identifier(doc),
        "file_name": doc.get("file_name") or doc.get("source"),
        "score": doc.get("score"),
        "summary": (doc.get("summary") or doc.get("content") or "")[:240],
    }
