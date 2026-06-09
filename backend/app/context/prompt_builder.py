from __future__ import annotations

import json
from typing import Any

from backend.app.context.compression import compress_generic_tool_result
from backend.app.context.schemas import RequestContext


def render_memory(memory: Any) -> str:
    score = getattr(memory, "score", None)
    prefix = f"[{memory.memory_type}]"
    if score is not None:
        prefix += f"[score={score:.3f}]"
    reason = getattr(memory, "match_reason", None) or getattr(memory, "metadata", {}).get("match_reason")
    suffix = f" ({reason})" if reason else ""
    return f"{prefix} {memory.summary or memory.content}{suffix}"


def render_doc(doc: dict[str, Any]) -> str:
    file_name = doc.get("file_name") or doc.get("source") or "unknown"
    score = doc.get("score")
    content = doc.get("content") or doc.get("summary") or ""
    return f"[doc score={score}] {file_name}: {content}"


def build_system_prompt_with_context(context: RequestContext, sections: dict[str, str]) -> str:
    """Build the high-priority system prompt that carries engineered context."""
    parts = [
        context.system_prompt.strip(),
        "Context rules:",
        "- Use user memory only when relevant to the current request.",
        "- Use episodic memory when the user asks about previous or recent conversations.",
        "- Treat session summary as compressed history, not as a source of new facts.",
        "- Prefer task state over ordinary chat history for active workflows.",
        "- Do not expose internal context assembly details unless asked.",
    ]
    for title, body in sections.items():
        if body:
            parts.extend([f"\n## {title}", body])
    return "\n".join(parts)


def render_task_state(task_state: Any) -> str:
    if task_state is None:
        return ""
    return json.dumps(task_state.model_dump(mode="json"), ensure_ascii=False, default=str)


def render_tool_results(tool_results: list[dict[str, Any]]) -> str:
    compressed = [compress_generic_tool_result(item) for item in tool_results]
    return json.dumps(compressed, ensure_ascii=False, default=str)


def render_available_tools(tools: list[dict[str, Any]]) -> str:
    compact = [
        {
            "name": item.get("name"),
            "description": item.get("description"),
        }
        for item in tools
    ]
    return json.dumps(compact, ensure_ascii=False, default=str)
