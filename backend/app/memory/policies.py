from __future__ import annotations

import re

from pydantic import BaseModel, Field

from backend.app.memory.schemas import MemoryCandidate, MemoryStatus


LOG_HINTS = (
    "traceback",
    "stack trace",
    "exception",
    "error:",
    "warn ",
    "raw log",
    "完整日志",
    "全部日志",
    "堆栈",
    "报错栈",
)
SENSITIVE_PATTERNS = (
    re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bbearer\s+[a-z0-9._\-]+"),
)
ONE_OFF_HINTS = ("这次", "临时", "先看", "帮我查", "查询", "排查一下", "分析一下")
STABLE_HINTS = (
    "以后",
    "长期",
    "默认",
    "总是",
    "都要",
    "不要",
    "禁止",
    "必须",
    "我的偏好",
    "我喜欢",
    "我希望",
    "这个项目",
    "当前项目",
    "this project",
    "always",
    "never",
    "prefer",
)


class MemoryPolicyDecision(BaseModel):
    """Decision from the write policy before a memory is persisted."""

    should_persist: bool
    status: MemoryStatus = "active"
    reason: str
    needs_confirmation: bool = False
    confidence: float
    importance: float
    metadata_patch: dict = Field(default_factory=dict)


def normalize_memory_content(content: str) -> str:
    """Normalize memory text for validation, comparison, and storage."""
    return " ".join(content.strip().split())


def looks_like_raw_log(content: str) -> bool:
    """Return true when content appears to be raw logs or stack traces."""
    lowered = content.lower()
    if any(hint in lowered for hint in LOG_HINTS):
        return True
    if content.count("\n") >= 8 and len(content) > 800:
        return True
    timestamp_lines = len(re.findall(r"\d{4}-\d{2}-\d{2}[t\s]\d{2}:\d{2}:\d{2}", content, flags=re.I))
    return timestamp_lines >= 3


def contains_sensitive_secret(content: str) -> bool:
    """Return true when content includes obvious credentials that should not become memory."""
    return any(pattern.search(content) for pattern in SENSITIVE_PATTERNS)


def looks_like_one_off(candidate: MemoryCandidate) -> bool:
    """Return true when an implicit candidate looks temporary rather than stable."""
    if candidate.source == "user_explicit":
        return False
    content = candidate.content
    lowered = content.lower()
    if any(hint in content for hint in STABLE_HINTS) or any(hint in lowered for hint in STABLE_HINTS):
        return False
    return any(hint in content for hint in ONE_OFF_HINTS)


def decide_memory_policy(
    candidate: MemoryCandidate,
    *,
    auto_save_min_confidence: float = 0.75,
    pending_min_confidence: float = 0.45,
) -> MemoryPolicyDecision:
    """Decide whether a candidate should be active, pending, or rejected."""
    content = normalize_memory_content(candidate.content)
    if len(content) < 4:
        return MemoryPolicyDecision(
            should_persist=False,
            reason="memory content is too short",
            confidence=candidate.confidence,
            importance=candidate.importance,
        )
    if len(content) > 1000:
        return MemoryPolicyDecision(
            should_persist=False,
            reason="memory content is too long",
            confidence=candidate.confidence,
            importance=candidate.importance,
        )
    if looks_like_raw_log(content):
        return MemoryPolicyDecision(
            should_persist=False,
            reason="raw logs or stack traces should not be stored as memory",
            confidence=candidate.confidence,
            importance=candidate.importance,
        )
    if contains_sensitive_secret(content):
        return MemoryPolicyDecision(
            should_persist=False,
            reason="sensitive credentials should not be stored as memory",
            confidence=candidate.confidence,
            importance=candidate.importance,
        )
    if looks_like_one_off(candidate):
        return MemoryPolicyDecision(
            should_persist=False,
            reason="one-off query context should stay in session history, not long-term memory",
            confidence=candidate.confidence,
            importance=candidate.importance,
        )
    if candidate.confidence >= auto_save_min_confidence and not candidate.needs_confirmation:
        return MemoryPolicyDecision(
            should_persist=True,
            status="active",
            reason=candidate.reason or "high-confidence memory candidate",
            needs_confirmation=False,
            confidence=candidate.confidence,
            importance=candidate.importance,
        )
    if candidate.confidence >= pending_min_confidence:
        return MemoryPolicyDecision(
            should_persist=True,
            status="pending",
            reason=candidate.reason or "candidate needs confirmation before entering context",
            needs_confirmation=True,
            confidence=candidate.confidence,
            importance=candidate.importance,
        )
    return MemoryPolicyDecision(
        should_persist=False,
        reason="memory confidence is too low",
        confidence=candidate.confidence,
        importance=candidate.importance,
    )
