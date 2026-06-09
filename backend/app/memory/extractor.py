from __future__ import annotations

import re

from backend.app.memory.schemas import MemoryCandidate


EXPLICIT_PATTERNS = [
    re.compile(r"(?:请|帮我)?记住[：:\s]*(?P<content>.+)", re.IGNORECASE),
    re.compile(r"(?:请|帮我)?记一下[：:\s]*(?P<content>.+)", re.IGNORECASE),
    re.compile(r"remember(?: that)?[：:\s]*(?P<content>.+)", re.IGNORECASE),
    re.compile(r"以后(?:都|请)?(?P<content>.+)", re.IGNORECASE),
]

IMPLICIT_PATTERNS = [
    (
        "preference",
        re.compile(r"(?:我的偏好是|我偏好|我喜欢|我希望)(?P<content>.+)", re.IGNORECASE),
        "user expressed a stable preference",
        0.82,
        0.7,
    ),
    (
        "preference",
        re.compile(r"(?:以后回答我时|以后回复我时|以后输出时)(?P<content>.+)", re.IGNORECASE),
        "user expressed a future response preference",
        0.86,
        0.75,
    ),
    (
        "constraint",
        re.compile(r"(?:不要|不能|禁止|不允许)(?P<content>自动.+|.+生产变更.+|.+执行.+)", re.IGNORECASE),
        "user expressed an operational constraint",
        0.86,
        0.8,
    ),
    (
        "profile",
        re.compile(r"(?:我是|我是一名|我现在是)(?P<content>.+)", re.IGNORECASE),
        "user stated profile information",
        0.76,
        0.55,
    ),
    (
        "profile",
        re.compile(r"(?:这个项目是|当前项目是|项目是)(?P<content>.+)", re.IGNORECASE),
        "user stated project background",
        0.82,
        0.65,
    ),
    (
        "knowledge",
        re.compile(r"(?:后端是|前端是|数据库是|向量库是)(?P<content>.+)", re.IGNORECASE),
        "user stated durable project knowledge",
        0.78,
        0.6,
    ),
]


def infer_memory_type(content: str) -> str:
    lowered = content.lower()
    if any(keyword in content for keyword in ("喜欢", "偏好", "习惯", "回答", "回复", "输出")) or "prefer" in lowered:
        return "preference"
    if any(keyword in content for keyword in ("必须", "不要", "只能", "约束")) or "must" in lowered:
        return "constraint"
    if any(keyword in content for keyword in ("我是", "我的", "我在", "个人开发", "项目", "公司")):
        return "profile"
    if any(keyword in content for keyword in ("后端", "前端", "数据库", "向量库")):
        return "knowledge"
    return "knowledge"


def normalize_extracted_content(content: str) -> str:
    """Normalize candidate content extracted from one user turn."""
    return " ".join(content.strip(" 。.，,：:").split())


def build_candidate(
    *,
    content: str,
    memory_type: str,
    source: str,
    extractor: str,
    reason: str,
    confidence: float,
    importance: float,
) -> MemoryCandidate | None:
    """Build a candidate after common cleanup and guardrails."""
    normalized = normalize_extracted_content(content)
    if not normalized:
        return None
    return MemoryCandidate(
        scope="user",
        memory_type=memory_type,  # type: ignore[arg-type]
        content=normalized,
        summary=normalized[:200],
        metadata={"extractor": extractor},
        source=source,  # type: ignore[arg-type]
        confidence=confidence,
        importance=importance,
        reason=reason,
    )


def extract_memory_candidates(user_content: str) -> list[MemoryCandidate]:
    """Extract long-term memory candidates with conservative Chinese/English rules."""
    candidates: list[MemoryCandidate] = []
    text = user_content.strip()
    for pattern in EXPLICIT_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        content = match.group("content")
        candidate = build_candidate(
            content=content,
            memory_type=infer_memory_type(content),
            source="user_explicit",
            extractor="explicit_pattern",
            reason="user explicitly asked the system to remember this",
            confidence=0.9,
            importance=0.75,
        )
        if candidate is not None:
            candidates.append(candidate)
    if candidates:
        return deduplicate_candidates(candidates)

    for memory_type, pattern, reason, confidence, importance in IMPLICIT_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        content = match.group("content")
        candidate = build_candidate(
            content=content,
            memory_type=memory_type,
            source="user_implicit",
            extractor="implicit_pattern",
            reason=reason,
            confidence=confidence,
            importance=importance,
        )
        if candidate is not None:
            candidates.append(candidate)
    return deduplicate_candidates(candidates)


def deduplicate_candidates(candidates: list[MemoryCandidate]) -> list[MemoryCandidate]:
    """Drop duplicate candidates produced by overlapping extraction rules."""
    seen: set[tuple[str, str]] = set()
    deduped: list[MemoryCandidate] = []
    for candidate in candidates:
        key = (candidate.memory_type, normalize_extracted_content(candidate.content).lower())
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped
