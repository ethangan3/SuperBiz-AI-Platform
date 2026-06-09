from __future__ import annotations

import json
import logging
import re
from typing import Any

from backend.app.memory.schemas import MemoryCandidate
from backend.app.services.llm import llm_service


logger = logging.getLogger("backend.memory.llm_extractor")


EXTRACTOR_SYSTEM_PROMPT = """You extract durable agent memories from a single user message.
Return strict JSON with a "memories" array. Each item must include:
should_save, memory_type, content, reason, confidence, importance, needs_confirmation.
Allowed memory_type values: preference, profile, task_state, episodic, knowledge, constraint.
Do not save one-off questions, raw logs, stack traces, credentials, or unconfirmed model guesses."""


async def extract_memory_candidates_with_llm(user_content: str) -> list[MemoryCandidate]:
    """Use the configured LLM to extract candidate memories, returning an empty list on failure."""
    try:
        response = await llm_service.complete_chat(
            messages=[
                {"role": "system", "content": EXTRACTOR_SYSTEM_PROMPT},
                {"role": "user", "content": user_content[:4000]},
            ],
            temperature=0,
            max_tokens=800,
        )
        payload = parse_json_object(response)
        memories = payload.get("memories")
        if not isinstance(memories, list):
            return []
        return [candidate for item in memories if (candidate := build_candidate_from_llm_item(item)) is not None]
    except Exception:
        logger.exception("LLM memory extraction failed; falling back to rule extractor")
        return []


def parse_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object from a model response that may include prose or fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.I).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.S)
        if not match:
            return {}
        value = json.loads(match.group(0))
    return value if isinstance(value, dict) else {}


def build_candidate_from_llm_item(item: Any) -> MemoryCandidate | None:
    """Convert one LLM extractor item into a MemoryCandidate."""
    if not isinstance(item, dict) or item.get("should_save") is False:
        return None
    memory_type = item.get("memory_type")
    content = str(item.get("content") or "").strip()
    if memory_type not in {"preference", "profile", "task_state", "episodic", "knowledge", "constraint"}:
        return None
    if not content:
        return None
    return MemoryCandidate(
        scope="user",
        memory_type=memory_type,
        content=content,
        summary=content[:200],
        metadata={"extractor": "llm"},
        source="user_implicit",
        confidence=float(item.get("confidence") or 0.6),
        importance=float(item.get("importance") or 0.5),
        reason=str(item.get("reason") or "LLM extracted durable memory candidate"),
        needs_confirmation=bool(item.get("needs_confirmation") or False),
    )
