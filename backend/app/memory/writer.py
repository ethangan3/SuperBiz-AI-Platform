from __future__ import annotations

from datetime import UTC, datetime, timedelta
import logging
from uuid import uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.memory.consolidator import MemoryConsolidator, memory_consolidator
from backend.app.memory.extractor import extract_memory_candidates
from backend.app.memory.llm_extractor import extract_memory_candidates_with_llm
from backend.app.memory.policies import decide_memory_policy, normalize_memory_content
from backend.app.memory.schemas import MemoryCandidate, MemoryItem, MemoryWriteReport
from backend.app.memory.store import MemoryStore, memory_store
from backend.app.memory.validator import validate_candidate_memory


RECENT_QUESTIONS_MEMORY_KIND = "recent_user_questions"
RECENT_QUESTIONS_LIMIT = 5
RECENT_QUESTIONS_EXPIRES_DAYS = 14
logger = logging.getLogger("backend.memory.writer")


class MemoryWriter:
    """Create durable memories from validated candidates."""

    def __init__(self, store: MemoryStore | None = None, consolidator: MemoryConsolidator | None = None) -> None:
        self.store = store or memory_store
        self.consolidator = consolidator or (MemoryConsolidator(self.store) if store is not None else memory_consolidator)

    async def write_from_user_message(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        session_id: str | None,
        content: str,
        source_message_id: str | None = None,
    ) -> list[MemoryItem]:
        """Extract and persist explicit long-term memories from a user message."""
        report = await self.write_from_user_message_with_report(
            db,
            user_id=user_id,
            session_id=session_id,
            content=content,
            source_message_id=source_message_id,
        )
        memory_ids = [*report.saved_memory_ids, *report.pending_memory_ids]
        memories: list[MemoryItem] = []
        for memory_id in memory_ids:
            item = await self.store.get_memory(db, memory_id, user_id=user_id)
            if item is not None:
                memories.append(item)
        return memories

    async def write_from_user_message_with_report(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        session_id: str | None,
        content: str,
        source_message_id: str | None = None,
    ) -> MemoryWriteReport:
        """Extract, validate, consolidate, and persist memories from one user message."""
        settings = get_settings()
        report = MemoryWriteReport()
        candidates = await self.extract_candidates(content)
        for candidate in candidates:
            report.candidates.append(candidate.model_dump(mode="json"))
            policy = decide_memory_policy(
                candidate,
                auto_save_min_confidence=settings.memory_auto_save_min_confidence,
                pending_min_confidence=settings.memory_pending_min_confidence,
            )
            if not policy.should_persist:
                report.rejected.append(
                    {
                        "content": candidate.content[:300],
                        "memory_type": candidate.memory_type,
                        "reason": policy.reason,
                        "confidence": candidate.confidence,
                    }
                )
                continue
            valid, validation_reason = validate_candidate_memory(candidate)
            if not valid:
                report.rejected.append(
                    {
                        "content": candidate.content[:300],
                        "memory_type": candidate.memory_type,
                        "reason": validation_reason,
                        "confidence": candidate.confidence,
                    }
                )
                continue
            now = datetime.now(UTC)
            metadata = {
                **candidate.metadata,
                **policy.metadata_patch,
                "policy_reason": policy.reason,
            }
            memory = MemoryItem(
                memory_id=str(uuid4()),
                user_id=user_id,
                session_id=session_id,
                scope=candidate.scope,
                memory_type=candidate.memory_type,
                content=normalize_memory_content(candidate.content),
                summary=candidate.summary,
                metadata=metadata,
                source=candidate.source,
                confidence=policy.confidence,
                importance=policy.importance,
                access_count=0,
                status=policy.status,
                reason=candidate.reason or policy.reason,
                needs_confirmation=policy.needs_confirmation,
                source_message_id=source_message_id,
                created_at=now,
                updated_at=now,
                expires_at=None,
            )
            result = await self.consolidator.consolidate(
                db,
                memory=memory,
                dedup_similarity_threshold=settings.memory_dedup_similarity_threshold,
            )
            if result.memory is None:
                continue
            if result.action == "merged":
                report.merged_memory_ids.append(result.memory.memory_id)
            elif result.memory.status == "active":
                report.saved_memory_ids.append(result.memory.memory_id)
            else:
                report.pending_memory_ids.append(result.memory.memory_id)
        return report

    async def extract_candidates(self, content: str) -> list[MemoryCandidate]:
        """Extract candidates with rule-first behavior and optional LLM supplement."""
        settings = get_settings()
        candidates = list(extract_memory_candidates(content))
        if settings.memory_extractor_provider == "llm":
            llm_candidates = await extract_memory_candidates_with_llm(content)
            candidates.extend(llm_candidates)
        return deduplicate_candidates(candidates)

    async def write_recent_question_memory(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        session_id: str | None,
        content: str,
    ) -> MemoryItem | None:
        """Maintain a rolling episodic memory of recent user questions across sessions."""
        question = compact_question(content)
        if not question or is_memory_probe_question(question):
            return None

        now = datetime.now(UTC)
        existing = await self.find_recent_questions_memory(db, user_id=user_id)
        questions = extract_recent_questions(existing)
        if not questions or questions[-1].get("content") != question:
            questions.append(
                {
                    "content": question,
                    "session_id": session_id,
                    "asked_at": now.isoformat(),
                }
            )
        questions = questions[-RECENT_QUESTIONS_LIMIT:]
        memory_content = build_recent_questions_content(questions)
        metadata = {
            "kind": RECENT_QUESTIONS_MEMORY_KIND,
            "questions": questions,
            "updated_by": "agent_runtime",
        }
        patch = {
            "session_id": session_id,
            "content": memory_content,
            "summary": f"Recent user question: {question[:200]}",
            "metadata": metadata,
            "confidence": 0.85,
            "importance": 0.6,
            "expires_at": now + timedelta(days=RECENT_QUESTIONS_EXPIRES_DAYS),
        }
        if existing is not None:
            return await self.store.update_memory(db, existing.memory_id, patch, user_id=user_id)

        memory = MemoryItem(
            memory_id=str(uuid4()),
            user_id=user_id,
            session_id=session_id,
            scope="user",
            memory_type="episodic",
            content=memory_content,
            summary=patch["summary"],
            metadata=metadata,
            source="system",
            confidence=0.85,
            importance=0.6,
            access_count=0,
            created_at=now,
            updated_at=now,
            expires_at=patch["expires_at"],
        )
        return await self.store.create_memory(db, memory)

    async def find_recent_questions_memory(self, db: AsyncSession, *, user_id: str) -> MemoryItem | None:
        """Return the rolling recent-question memory for a user if it exists."""
        memories = await self.store.list_memories(db, user_id=user_id, memory_type="episodic")
        for item in memories:
            if item.metadata.get("kind") == RECENT_QUESTIONS_MEMORY_KIND:
                return item
        return None


def compact_question(content: str, max_chars: int = 500) -> str:
    """Normalize and cap a user question before saving it as episodic memory."""
    compact = " ".join(content.strip().split())
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 14] + "...[truncated]"


def is_memory_probe_question(content: str) -> bool:
    """Return whether a question is asking about memory itself and should not shift recency."""
    lowered = content.lower()
    english_probe = any(
        phrase in lowered
        for phrase in (
            "what did i ask",
            "what was my question",
            "what did we talk about",
            "previous question",
            "last question",
        )
    )
    chinese_probe = any(keyword in content for keyword in ("刚才", "上次", "之前", "前面")) and any(
        keyword in content for keyword in ("问", "询问", "聊", "说")
    )
    return english_probe or chinese_probe


def extract_recent_questions(memory: MemoryItem | None) -> list[dict]:
    """Extract recent question metadata from an existing memory item."""
    if memory is None:
        return []
    questions = memory.metadata.get("questions")
    if not isinstance(questions, list):
        return []
    return [item for item in questions if isinstance(item, dict) and isinstance(item.get("content"), str)]


def build_recent_questions_content(questions: list[dict]) -> str:
    """Render recent questions with retrieval-friendly Chinese and English cues."""
    lines = [
        "Recent previous user questions. 用户 最近 刚才 上一次 之前 询问 的 问题 列表:",
    ]
    for index, item in enumerate(reversed(questions), 1):
        asked_at = item.get("asked_at") or ""
        content = item.get("content") or ""
        lines.append(f"{index}. {asked_at} - {content}")
    return "\n".join(lines)


memory_writer = MemoryWriter()


def deduplicate_candidates(candidates: list[MemoryCandidate]) -> list[MemoryCandidate]:
    """Deduplicate candidates across rule and optional LLM extractors."""
    seen: set[tuple[str, str]] = set()
    deduped: list[MemoryCandidate] = []
    for candidate in candidates:
        key = (candidate.memory_type, normalize_memory_content(candidate.content).lower())
        if key in seen:
            logger.debug("duplicate memory candidate dropped type=%s", candidate.memory_type)
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped
