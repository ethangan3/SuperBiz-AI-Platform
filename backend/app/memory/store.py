from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.memory.schemas import MemoryItem
from backend.app.models import AgentMemory


def utc_now() -> datetime:
    return datetime.now(UTC)


def memory_to_item(memory: AgentMemory, *, score: float | None = None) -> MemoryItem:
    metadata = dict(memory.memory_metadata or {})
    if score is not None:
        metadata["score"] = score
    return MemoryItem(
        memory_id=memory.id,
        user_id=memory.user_id,
        session_id=memory.session_id,
        scope=memory.scope,  # type: ignore[arg-type]
        memory_type=memory.memory_type,  # type: ignore[arg-type]
        content=memory.content,
        summary=memory.summary,
        metadata=metadata,
        source=memory.source,  # type: ignore[arg-type]
        confidence=memory.confidence,
        importance=memory.importance,
        access_count=memory.access_count,
        status=getattr(memory, "status", "active"),  # type: ignore[arg-type]
        reason=getattr(memory, "reason", None),
        needs_confirmation=getattr(memory, "needs_confirmation", False),
        source_message_id=getattr(memory, "source_message_id", None),
        last_accessed_at=getattr(memory, "last_accessed_at", None),
        embedding_status=getattr(memory, "embedding_status", None),
        embedding_model=getattr(memory, "embedding_model", None),
        embedding_updated_at=getattr(memory, "embedding_updated_at", None),
        created_at=memory.created_at,
        updated_at=memory.updated_at,
        expires_at=memory.expires_at,
    )


class MemoryStore:
    """SQLAlchemy-backed memory store."""

    async def create_memory(self, db: AsyncSession, memory: MemoryItem) -> MemoryItem:
        """Persist a MemoryItem and return the stored item."""
        row = AgentMemory(
            id=memory.memory_id or str(uuid4()),
            user_id=memory.user_id,
            session_id=memory.session_id,
            scope=memory.scope,
            memory_type=memory.memory_type,
            content=memory.content,
            summary=memory.summary,
            memory_metadata=memory.metadata,
            source=memory.source,
            confidence=memory.confidence,
            importance=memory.importance,
            access_count=memory.access_count,
            status=memory.status,
            reason=memory.reason,
            needs_confirmation=memory.needs_confirmation,
            source_message_id=memory.source_message_id,
            last_accessed_at=memory.last_accessed_at,
            embedding_status=memory.embedding_status,
            embedding_model=memory.embedding_model,
            embedding_updated_at=memory.embedding_updated_at,
            expires_at=memory.expires_at,
        )
        db.add(row)
        await db.flush()
        return memory_to_item(row)

    async def get_memory(self, db: AsyncSession, memory_id: str, *, user_id: str | None = None) -> MemoryItem | None:
        """Return one memory by id, optionally scoped to a user."""
        statement = select(AgentMemory).where(AgentMemory.id == memory_id)
        if user_id is not None:
            statement = statement.where(AgentMemory.user_id == user_id)
        result = await db.execute(statement)
        row = result.scalar_one_or_none()
        return memory_to_item(row) if row is not None else None

    async def update_memory(
        self,
        db: AsyncSession,
        memory_id: str,
        patch: dict,
        *,
        user_id: str | None = None,
    ) -> MemoryItem | None:
        """Patch mutable memory fields."""
        statement = select(AgentMemory).where(AgentMemory.id == memory_id)
        if user_id is not None:
            statement = statement.where(AgentMemory.user_id == user_id)
        result = await db.execute(statement)
        row = result.scalar_one_or_none()
        if row is None:
            return None
        field_map = {"metadata": "memory_metadata"}
        nullable_fields = {
            "summary",
            "expires_at",
            "reason",
            "source_message_id",
            "last_accessed_at",
            "embedding_status",
            "embedding_model",
            "embedding_updated_at",
        }
        for key, value in patch.items():
            if value is None and key not in nullable_fields:
                continue
            setattr(row, field_map.get(key, key), value)
        row.updated_at = utc_now()
        await db.flush()
        return memory_to_item(row)

    async def delete_memory(self, db: AsyncSession, memory_id: str, *, user_id: str | None = None) -> bool:
        """Delete a memory row."""
        statement = delete(AgentMemory).where(AgentMemory.id == memory_id)
        if user_id is not None:
            statement = statement.where(AgentMemory.user_id == user_id)
        result = await db.execute(statement)
        return bool(result.rowcount)

    async def list_memories(
        self,
        db: AsyncSession,
        user_id: str,
        memory_type: str | None = None,
        status: str | None = "active",
    ) -> list[MemoryItem]:
        """List non-expired memories for a user, optionally filtered by type and status."""
        now = utc_now()
        statement = select(AgentMemory).where(
            AgentMemory.user_id == user_id,
            or_(AgentMemory.expires_at.is_(None), AgentMemory.expires_at > now),
        )
        if memory_type:
            statement = statement.where(AgentMemory.memory_type == memory_type)
        if status:
            statement = statement.where(AgentMemory.status == status)
        statement = statement.order_by(AgentMemory.importance.desc(), AgentMemory.updated_at.desc())
        result = await db.execute(statement)
        return [memory_to_item(row) for row in result.scalars().all()]

    async def search_memories(
        self,
        db: AsyncSession,
        user_id: str,
        query: str,
        memory_types: list[str] | None = None,
        top_k: int = 5,
    ) -> list[MemoryItem]:
        """Search memories with keyword/simple-similarity fallback."""
        from backend.app.memory.retriever import MemoryRetriever

        return await MemoryRetriever(self).search_memories(
            db,
            user_id=user_id,
            query=query,
            memory_types=memory_types,
            top_k=top_k,
        )


memory_store = MemoryStore()


class InMemoryMemoryStore:
    """In-memory MemoryStore-compatible adapter for unit tests and local experiments."""

    def __init__(self) -> None:
        self.items: dict[str, MemoryItem] = {}

    async def create_memory(self, _db, memory: MemoryItem) -> MemoryItem:
        self.items[memory.memory_id] = memory
        return memory

    async def get_memory(self, _db, memory_id: str, *, user_id: str | None = None) -> MemoryItem | None:
        item = self.items.get(memory_id)
        if item is None or (user_id is not None and item.user_id != user_id):
            return None
        return item

    async def update_memory(self, _db, memory_id: str, patch: dict, *, user_id: str | None = None) -> MemoryItem | None:
        item = await self.get_memory(_db, memory_id, user_id=user_id)
        if item is None:
            return None
        data = item.model_dump()
        nullable_fields = {
            "summary",
            "expires_at",
            "reason",
            "source_message_id",
            "last_accessed_at",
            "embedding_status",
            "embedding_model",
            "embedding_updated_at",
        }
        data.update({key: value for key, value in patch.items() if value is not None or key in nullable_fields})
        data["updated_at"] = utc_now()
        updated = MemoryItem(**data)
        self.items[memory_id] = updated
        return updated

    async def delete_memory(self, _db, memory_id: str, *, user_id: str | None = None) -> bool:
        item = await self.get_memory(_db, memory_id, user_id=user_id)
        if item is None:
            return False
        del self.items[memory_id]
        return True

    async def list_memories(
        self,
        _db,
        user_id: str,
        memory_type: str | None = None,
        status: str | None = "active",
    ) -> list[MemoryItem]:
        now = utc_now()
        items = [
            item
            for item in self.items.values()
            if item.user_id == user_id and (item.expires_at is None or item.expires_at > now)
        ]
        if memory_type:
            items = [item for item in items if item.memory_type == memory_type]
        if status:
            items = [item for item in items if item.status == status]
        return sorted(items, key=lambda item: (item.importance, item.updated_at), reverse=True)

    async def search_memories(
        self,
        db,
        user_id: str,
        query: str,
        memory_types: list[str] | None = None,
        top_k: int = 5,
    ) -> list[MemoryItem]:
        from backend.app.memory.retriever import MemoryRetriever

        return await MemoryRetriever(self).search_memories(
            db,
            user_id=user_id,
            query=query,
            memory_types=memory_types,
            top_k=top_k,
        )
