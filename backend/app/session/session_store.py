from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import ChatMessage, ChatSession


def utc_now() -> datetime:
    return datetime.now(UTC)


class SessionStore:
    """Adapter around existing chat session/message persistence."""

    async def append_message(
        self,
        db: AsyncSession,
        *,
        session_id: str,
        user_id: str,
        role: str,
        content: str,
        metadata: dict | None = None,
    ) -> ChatMessage:
        """Append a message to a user-owned session."""
        session = await db.get(ChatSession, session_id)
        if session is None or session.user_id != user_id:
            raise ValueError("session not found for user")
        message = ChatMessage(
            session_id=session_id,
            role=role,
            content=content,
            message_metadata=metadata or {},
        )
        session.updated_at = utc_now()
        db.add(message)
        await db.flush()
        return message

    async def get_recent_messages(self, db: AsyncSession, *, session_id: str, limit: int = 6) -> list[ChatMessage]:
        """Return recent messages ordered from oldest to newest."""
        result = await db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
        )
        return list(reversed(result.scalars().all()))

    async def get_session_summary(self, db: AsyncSession, session_id: str) -> str | None:
        """Return current session summary."""
        session = await db.get(ChatSession, session_id)
        return session.summary if session is not None else None

    async def update_session_summary(self, db: AsyncSession, session_id: str, summary: str) -> None:
        """Persist a new session summary."""
        session = await db.get(ChatSession, session_id)
        if session is None:
            return
        session.summary = summary
        session.summary_updated_at = utc_now()
        session.updated_at = utc_now()
        await db.flush()


session_store = SessionStore()
