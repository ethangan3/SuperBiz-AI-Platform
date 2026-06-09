from collections.abc import Callable
from typing import Any


class ContextBudgetManager:
    """Character-budget helper used before tokenizer support is introduced."""

    def truncate_text(self, text: str, max_chars: int) -> str:
        """Return text capped at max_chars, preserving an explicit truncation marker."""
        if max_chars <= 0:
            return ""
        if len(text) <= max_chars:
            return text
        marker = "\n...[truncated]"
        if len(marker) >= max_chars:
            return text[:max_chars]
        return text[: max(0, max_chars - len(marker))] + marker

    def estimate_size(self, context_part: Any) -> int:
        """Estimate context size with a lightweight character-count fallback."""
        if context_part is None:
            return 0
        if isinstance(context_part, str):
            return len(context_part)
        if isinstance(context_part, dict):
            return sum(len(str(key)) + self.estimate_size(value) for key, value in context_part.items())
        if isinstance(context_part, list | tuple):
            return sum(self.estimate_size(item) for item in context_part)
        return len(str(context_part))

    def fit_items_by_budget(
        self,
        items: list[Any],
        max_chars: int,
        *,
        render: Callable[[Any], str] | None = None,
        sort_key: Callable[[Any], Any] | None = None,
        reverse: bool = True,
    ) -> list[Any]:
        """Pick items until the estimated max_chars budget is exhausted."""
        ordered_items = sorted(items, key=sort_key, reverse=reverse) if sort_key else list(items)
        selected: list[Any] = []
        used = 0
        for item in ordered_items:
            rendered = render(item) if render else str(item)
            size = self.estimate_size(rendered)
            if used + size > max_chars:
                continue
            selected.append(item)
            used += size
        return selected

    def build_budget_report(self, parts: dict[str, Any], limits: dict[str, int]) -> dict[str, dict[str, int | bool]]:
        """Build a per-section budget report for debug and AgentRun metadata."""
        report: dict[str, dict[str, int | bool]] = {}
        for name, value in parts.items():
            used = self.estimate_size(value)
            limit = limits.get(name, 0)
            report[name] = {"used": used, "limit": limit, "overflow": bool(limit and used > limit)}
        return report


context_budget_manager = ContextBudgetManager()
