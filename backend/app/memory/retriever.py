from __future__ import annotations

from datetime import UTC, datetime
import math
import re

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.memory.schemas import MemorySearchResult
from backend.app.memory.store import MemoryStore, memory_store


def tokenize(text: str) -> set[str]:
    tokens: set[str] = set()
    for item in re.findall(r"[\w\u4e00-\u9fff]+", text):
        token = item.lower().strip()
        if not token:
            continue
        tokens.add(token)
        cjk_chars = [char for char in token if "\u4e00" <= char <= "\u9fff"]
        if cjk_chars:
            tokens.update(cjk_chars)
            tokens.update("".join(cjk_chars[index : index + 2]) for index in range(len(cjk_chars) - 1))
    return tokens


def semantic_similarity(query: str, content: str) -> float:
    """Keyword/Jaccard fallback; TODO: replace with embedding similarity adapter."""
    query_tokens = tokenize(query)
    content_tokens = tokenize(content)
    if not query_tokens or not content_tokens:
        return 0.0
    return len(query_tokens & content_tokens) / len(query_tokens | content_tokens)


def recency_score(updated_at: datetime) -> float:
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=UTC)
    days = max((datetime.now(UTC) - updated_at).total_seconds() / 86400, 0)
    return 1 / (1 + math.log1p(days))


def access_frequency_score(access_count: int) -> float:
    return min(math.log1p(max(access_count, 0)) / math.log(20), 1.0)


class MemoryRetriever:
    """Retrieve memories with hybrid scoring and DB/user filters."""

    def __init__(self, store: MemoryStore | None = None) -> None:
        self.store = store or memory_store

    async def search_memories(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        query: str,
        memory_types: list[str] | None = None,
        top_k: int = 5,
    ) -> list[MemorySearchResult]:
        """Return top_k active memories for a user and optional memory types."""
        candidates = await self.store.list_memories(db, user_id=user_id, status="active")
        if memory_types:
            allowed = set(memory_types)
            candidates = [item for item in candidates if item.memory_type in allowed]
        scored: list[MemorySearchResult] = []
        for item in candidates:
            similarity = semantic_similarity(query, f"{item.summary or ''} {item.content}")
            importance = item.importance
            recency = recency_score(item.updated_at)
            confidence = item.confidence
            access_frequency = access_frequency_score(item.access_count)
            score = (
                0.45 * similarity
                + 0.20 * importance
                + 0.15 * recency
                + 0.10 * confidence
                + 0.10 * access_frequency
            )
            breakdown = {
                "semantic_similarity": round(similarity, 6),
                "importance": round(importance, 6),
                "recency": round(recency, 6),
                "confidence": round(confidence, 6),
                "access_frequency": round(access_frequency, 6),
                "weights": {
                    "semantic_similarity": 0.45,
                    "importance": 0.20,
                    "recency": 0.15,
                    "confidence": 0.10,
                    "access_frequency": 0.10,
                },
            }
            data = item.model_dump()
            metadata = dict(data.get("metadata") or {})
            metadata["score"] = round(score, 6)
            metadata["score_breakdown"] = breakdown
            metadata["match_reason"] = build_match_reason(item.memory_type, similarity, item.importance)
            data["metadata"] = metadata
            scored.append(
                MemorySearchResult(
                    **data,
                    score=round(score, 6),
                    score_breakdown=breakdown,
                    match_reason=metadata["match_reason"],
                )
            )
        scored.sort(key=lambda item: item.score, reverse=True)
        selected = scored[:top_k]
        await self.mark_accessed(db, [item.memory_id for item in selected])
        return selected

    async def mark_accessed(self, db: AsyncSession, memory_ids: list[str]) -> None:
        """Increment access counters for selected memories."""
        if not memory_ids:
            return
        if db is None:
            await self.mark_in_memory_accessed(memory_ids)
            return
        from sqlalchemy import select
        from backend.app.models import AgentMemory

        result = await db.execute(select(AgentMemory).where(AgentMemory.id.in_(memory_ids)))
        for row in result.scalars().all():
            row.access_count += 1
            row.last_accessed_at = datetime.now(UTC)
        await db.flush()

    async def mark_in_memory_accessed(self, memory_ids: list[str]) -> None:
        """Update access metadata when tests use the in-memory store."""
        items = getattr(self.store, "items", None)
        if not isinstance(items, dict):
            return
        now = datetime.now(UTC)
        for memory_id in memory_ids:
            item = items.get(memory_id)
            if item is None:
                continue
            data = item.model_dump()
            data["access_count"] = item.access_count + 1
            data["last_accessed_at"] = now
            items[memory_id] = type(item)(**data)


def build_match_reason(memory_type: str, similarity: float, importance: float) -> str:
    """Explain why a memory was selected for debug output."""
    if similarity > 0:
        return f"{memory_type} memory matched query terms with similarity {similarity:.3f}"
    if importance >= 0.7:
        return f"{memory_type} memory selected by high importance fallback"
    return f"{memory_type} memory selected by recency/confidence fallback"


memory_retriever = MemoryRetriever()
