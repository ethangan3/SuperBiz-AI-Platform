from __future__ import annotations

from backend.app.context.budget_manager import context_budget_manager
from backend.app.models import ChatMessage


class SummaryService:
    """Simple extractive session summary service with an LLM-ready seam."""

    def build_summary(
        self,
        *,
        existing_summary: str | None,
        messages: list[ChatMessage],
        max_chars: int = 2000,
    ) -> str:
        """Build a compact summary from existing summary and recent messages."""
        lines: list[str] = []
        if existing_summary:
            lines.append("Existing summary:")
            lines.append(existing_summary)
        lines.append("Recent turns:")
        for message in messages[-10:]:
            role = "User" if message.role == "user" else "Assistant" if message.role == "assistant" else message.role
            text = " ".join(message.content.strip().split())
            if text:
                lines.append(f"- {role}: {text[:500]}")
        return context_budget_manager.truncate_text("\n".join(lines), max_chars)

    def should_refresh_summary(self, *, total_message_count: int, threshold: int) -> bool:
        """Return whether a session has enough messages to refresh summary."""
        return total_message_count >= threshold


summary_service = SummaryService()
