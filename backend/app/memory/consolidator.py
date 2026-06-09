from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.memory.retriever import semantic_similarity
from backend.app.memory.schemas import MemoryItem
from backend.app.memory.store import MemoryStore, memory_store


CONFLICT_PAIRS = (
    (("简洁", "简短", "少一点", "concise", "brief"), ("详细", "完整", "多一点", "detail")),
    (("不要自动", "禁止自动", "不允许自动", "never auto"), ("自动执行", "可以自动", "允许自动")),
)


class MemoryConsolidationResult(BaseModel):
    """Result of dedup/conflict handling for one candidate memory."""

    action: str
    memory: MemoryItem | None = None
    reason: str | None = None


class MemoryConsolidator:
    """Deduplicate and conflict-check memories before inserting new rows."""

    def __init__(self, store: MemoryStore | None = None) -> None:
        self.store = store or memory_store

    async def consolidate(
        self,
        db: AsyncSession,
        *,
        memory: MemoryItem,
        dedup_similarity_threshold: float = 0.86,
    ) -> MemoryConsolidationResult:
        """Merge duplicates, mark conflicts pending, or create a new memory."""
        existing_items = await self.store.list_memories(
            db,
            user_id=memory.user_id,
            memory_type=memory.memory_type,
            status=None,
        )
        existing_items = [item for item in existing_items if item.status != "archived"]
        active_items = [item for item in existing_items if item.status == "active"]
        duplicate = find_duplicate_memory(memory, active_items, threshold=dedup_similarity_threshold)
        if duplicate is not None and memory.status == "active":
            updated = await self.merge_duplicate(db, existing=duplicate, incoming=memory)
            return MemoryConsolidationResult(
                action="merged",
                memory=updated,
                reason="similar active memory already existed",
            )

        if memory.status == "active":
            conflict = find_conflicting_memory(memory, active_items)
            if conflict is not None:
                memory.status = "pending_conflict"
                memory.needs_confirmation = True
                memory.reason = f"Potential conflict with memory {conflict.memory_id}: {memory.reason or ''}".strip()
                metadata = dict(memory.metadata)
                metadata["conflict_with_memory_id"] = conflict.memory_id
                metadata["conflict_with_content"] = conflict.content[:300]
                memory.metadata = metadata

        created = await self.store.create_memory(db, memory)
        return MemoryConsolidationResult(action="created", memory=created, reason=created.reason)

    async def merge_duplicate(
        self,
        db: AsyncSession,
        *,
        existing: MemoryItem,
        incoming: MemoryItem,
    ) -> MemoryItem | None:
        """Merge duplicate memory signal into the existing active memory."""
        metadata = dict(existing.metadata)
        metadata["consolidated_count"] = int(metadata.get("consolidated_count") or 0) + 1
        metadata["last_consolidated_content"] = incoming.content[:300]
        metadata["last_consolidated_at"] = datetime.now(UTC).isoformat()
        return await self.store.update_memory(
            db,
            existing.memory_id,
            {
                "summary": incoming.summary or existing.summary,
                "metadata": metadata,
                "confidence": max(existing.confidence, incoming.confidence),
                "importance": max(existing.importance, incoming.importance),
                "access_count": existing.access_count + 1,
                "reason": existing.reason or incoming.reason,
            },
            user_id=existing.user_id,
        )


def find_duplicate_memory(
    incoming: MemoryItem,
    existing_items: list[MemoryItem],
    *,
    threshold: float,
) -> MemoryItem | None:
    """Return the first existing memory that is close enough to be treated as duplicate."""
    incoming_norm = normalize_for_compare(incoming.content)
    for item in existing_items:
        if normalize_for_compare(item.content) == incoming_norm:
            return item
        similarity = semantic_similarity(incoming.content, item.content)
        if similarity >= threshold:
            return item
    return None


def find_conflicting_memory(incoming: MemoryItem, existing_items: list[MemoryItem]) -> MemoryItem | None:
    """Return a conflicting active memory using simple antonym rules."""
    for item in existing_items:
        if has_conflict(incoming.content, item.content):
            return item
    return None


def has_conflict(left: str, right: str) -> bool:
    """Detect simple preference/constraint conflicts."""
    left_lower = left.lower()
    right_lower = right.lower()
    for group_a, group_b in CONFLICT_PAIRS:
        left_a = any(term in left_lower for term in group_a)
        left_b = any(term in left_lower for term in group_b)
        right_a = any(term in right_lower for term in group_a)
        right_b = any(term in right_lower for term in group_b)
        if (left_a and right_b) or (left_b and right_a):
            return True
    return False


def normalize_for_compare(value: str) -> str:
    """Normalize memory text for duplicate comparison."""
    return "".join(value.lower().split())


memory_consolidator = MemoryConsolidator()
