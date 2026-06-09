from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from backend.app.context.budget_manager import ContextBudgetManager
from backend.app.context.compression import compress_loki_result
from backend.app.context.context_assembler import ContextAssembler
from backend.app.context.policy import context_policy
from backend.app.context.schemas import Message, RequestContext
from backend.app.memory.extractor import extract_memory_candidates
from backend.app.memory.policies import decide_memory_policy
from backend.app.memory.retriever import MemoryRetriever
from backend.app.memory.schemas import MemoryItem, MemorySearchResult
from backend.app.memory.store import InMemoryMemoryStore
from backend.app.memory.writer import MemoryWriter
from backend.app.models import ChatMessage
from backend.app.services.aiops_runtime import compress_evidence_for_prompt
from backend.app.session.session_store import session_store
from backend.app.task.task_manager import task_manager
from backend.app.task.task_state import TaskStateCreateRequest


def make_memory(
    memory_id: str,
    content: str,
    *,
    user_id: str = "user-1",
    memory_type: str = "preference",
    importance: float = 0.5,
    updated_offset_days: int = 0,
    status: str = "active",
) -> MemoryItem:
    now = datetime.now(UTC) - timedelta(days=updated_offset_days)
    return MemoryItem(
        memory_id=memory_id,
        user_id=user_id,
        memory_type=memory_type,  # type: ignore[arg-type]
        content=content,
        summary=content[:120],
        metadata={},
        source="manual",
        confidence=0.8,
        importance=importance,
        access_count=0,
        status=status,  # type: ignore[arg-type]
        created_at=now,
        updated_at=now,
    )


class FakeScalarResult:
    def __init__(self, rows: list) -> None:
        self.rows = rows

    def all(self) -> list:
        return self.rows


class FakeExecuteResult:
    def __init__(self, rows: list) -> None:
        self.rows = rows

    def scalars(self) -> FakeScalarResult:
        return FakeScalarResult(self.rows)

    def scalar_one_or_none(self):
        return self.rows[0] if self.rows else None


class FakeSessionDb:
    def __init__(self, rows: list[ChatMessage]) -> None:
        self.rows = rows

    async def execute(self, _statement) -> FakeExecuteResult:
        return FakeExecuteResult(self.rows)


class FakeTaskDb:
    def __init__(self) -> None:
        self.row = None

    def add(self, row) -> None:
        self.row = row

    async def flush(self) -> None:
        return None

    async def execute(self, _statement) -> FakeExecuteResult:
        return FakeExecuteResult([self.row] if self.row is not None else [])


def test_memory_item_creation_and_validation() -> None:
    memory = make_memory("memory-1", "User prefers concise Python examples.")

    assert memory.memory_id == "memory-1"
    assert memory.memory_type == "preference"
    assert memory.confidence == 0.8


@pytest.mark.asyncio
async def test_in_memory_store_crud() -> None:
    store = InMemoryMemoryStore()
    memory = make_memory("memory-1", "User prefers concise answers.")

    created = await store.create_memory(None, memory)
    fetched = await store.get_memory(None, "memory-1", user_id="user-1")
    updated = await store.update_memory(None, "memory-1", {"summary": "Concise answers"}, user_id="user-1")
    deleted = await store.delete_memory(None, "memory-1", user_id="user-1")

    assert created.memory_id == "memory-1"
    assert fetched is not None
    assert updated is not None
    assert updated.summary == "Concise answers"
    assert deleted is True


@pytest.mark.asyncio
async def test_memory_retriever_returns_top_k_with_score() -> None:
    store = InMemoryMemoryStore()
    await store.create_memory(None, make_memory("relevant", "User prefers Python API examples.", importance=0.8))
    await store.create_memory(None, make_memory("irrelevant", "User likes dashboard color themes.", importance=0.2))

    retriever = MemoryRetriever(store)  # type: ignore[arg-type]
    results = await retriever.search_memories(
        None,  # type: ignore[arg-type]
        user_id="user-1",
        query="python api example",
        memory_types=["preference"],
        top_k=1,
    )

    assert len(results) == 1
    assert results[0].memory_id == "relevant"
    assert results[0].score > 0
    assert results[0].metadata["score"] == results[0].score
    assert "score_breakdown" in results[0].metadata
    assert results[0].match_reason


@pytest.mark.asyncio
async def test_pending_memory_is_not_retrieved_for_context() -> None:
    store = InMemoryMemoryStore()
    await store.create_memory(None, make_memory("active", "User prefers concise answers.", status="active"))
    await store.create_memory(None, make_memory("pending", "User may prefer verbose answers.", status="pending"))

    retriever = MemoryRetriever(store)  # type: ignore[arg-type]
    results = await retriever.search_memories(
        None,  # type: ignore[arg-type]
        user_id="user-1",
        query="my answer preference",
        memory_types=["preference"],
        top_k=5,
    )

    assert [item.memory_id for item in results] == ["active"]


@pytest.mark.asyncio
async def test_recent_question_memory_is_retrievable_across_sessions() -> None:
    store = InMemoryMemoryStore()
    writer = MemoryWriter(store)  # type: ignore[arg-type]
    saved = await writer.write_recent_question_memory(
        None,  # type: ignore[arg-type]
        user_id="user-1",
        session_id="session-1",
        content="总结这个知识库里 CPU 使用率过高的排查步骤",
    )
    skipped = await writer.write_recent_question_memory(
        None,  # type: ignore[arg-type]
        user_id="user-1",
        session_id="session-2",
        content="我刚才询问了什么问题？",
    )

    retriever = MemoryRetriever(store)  # type: ignore[arg-type]
    results = await retriever.search_memories(
        None,  # type: ignore[arg-type]
        user_id="user-1",
        query="我刚才询问了什么问题",
        memory_types=["episodic"],
        top_k=1,
    )

    assert saved is not None
    assert skipped is None
    assert len(results) == 1
    assert "CPU 使用率过高" in results[0].content


@pytest.mark.asyncio
async def test_session_store_returns_recent_messages_oldest_first() -> None:
    now = datetime.now(UTC)
    rows_desc = [
        ChatMessage(id="m3", session_id="s1", role="assistant", content="third", message_metadata={}, created_at=now),
        ChatMessage(id="m2", session_id="s1", role="user", content="second", message_metadata={}, created_at=now),
    ]

    recent = await session_store.get_recent_messages(FakeSessionDb(rows_desc), session_id="s1", limit=2)  # type: ignore[arg-type]

    assert [message.content for message in recent] == ["second", "third"]


@pytest.mark.asyncio
async def test_task_manager_create_and_update_slots() -> None:
    db = FakeTaskDb()
    created = await task_manager.create_task(
        db,  # type: ignore[arg-type]
        user_id="user-1",
        payload=TaskStateCreateRequest(session_id="session-1", task_type="aiops_diagnosis"),
    )
    updated = await task_manager.update_slots(
        db,  # type: ignore[arg-type]
        task_id=created.task_id,
        user_id="user-1",
        slots={"service_name": "payment-api"},
    )

    assert created.status == "created"
    assert updated is not None
    assert updated.slots["service_name"] == "payment-api"


def test_context_assembler_generates_messages_with_memory() -> None:
    base_memory = make_memory("memory-1", "User prefers incident answers with action items.", importance=0.9)
    memory = MemorySearchResult(**base_memory.model_dump(), score=0.95)
    assembler = ContextAssembler()

    result = assembler.assemble(
        RequestContext(
            user_id="user-1",
            session_id="session-1",
            query="How should we handle this alert?",
            system_prompt="You are an AIOps assistant.",
            recent_messages=[Message(role="user", content="Previous question", metadata={})],
            session_summary="The session is about payment latency.",
            retrieved_memories=[memory],
        )
    )

    assert result.messages[0]["role"] == "system"
    assert result.messages[-1] == {"role": "user", "content": "How should we handle this alert?"}
    assert "Relevant User Memories" in result.messages[0]["content"]
    assert result.included["memory_ids"] == ["memory-1"]
    assert result.selected_memories[0]["memory_id"] == "memory-1"


def test_budget_manager_truncates_to_limit() -> None:
    manager = ContextBudgetManager()
    truncated = manager.truncate_text("x" * 50, 10)

    assert len(truncated) <= 10


def test_loki_compression_limits_raw_log_samples() -> None:
    compressed = compress_loki_result(
        {
            "source": "loki",
            "query": "{service=\"api\"}",
            "logs": [{"message": "error " * 500, "level": "ERROR"} for _ in range(20)],
        }
    )
    encoded = json.dumps(compressed)

    assert compressed["count"] == 20
    assert len(compressed["samples"]) == 5
    assert len(compressed["samples"][0]["message"]) <= 500
    assert len(encoded) < 4000


def test_aiops_evidence_prompt_compression_keeps_payload_small() -> None:
    item = {
        "step_id": "logs",
        "title": "Query logs",
        "tool_name": "query_logs",
        "arguments": {"service_name": "api"},
        "duration_ms": 12,
        "payload": {"logs": [{"message": "timeout " * 400} for _ in range(30)]},
        "summary": "matched logs",
    }

    compressed = compress_evidence_for_prompt(item)
    encoded = json.dumps(compressed)

    assert len(compressed["payload"]["samples"]) == 5
    assert len(encoded) < 4000


def test_explicit_memory_extractor_uses_conservative_rules() -> None:
    candidates = extract_memory_candidates("remember that I prefer concise Python examples")

    assert len(candidates) == 1
    assert candidates[0].source == "user_explicit"
    assert candidates[0].memory_type == "preference"


def test_chinese_memory_extractor_detects_preference_profile_and_constraint() -> None:
    preference = extract_memory_candidates("以后回答我时先给结论，再给步骤。")
    profile = extract_memory_candidates("这个项目是 SuperBiz AI Platform，后端是 FastAPI。")
    constraint = extract_memory_candidates("不要自动执行生产变更。")

    assert any(item.memory_type == "preference" for item in preference)
    assert any(item.memory_type in {"profile", "knowledge"} for item in profile)
    assert any(item.memory_type == "constraint" for item in constraint)


def test_memory_policy_rejects_one_off_logs_and_marks_low_confidence_pending() -> None:
    rejected = extract_memory_candidates("记住：traceback error: " + "boom " * 200)
    assert rejected
    rejected_decision = decide_memory_policy(rejected[0])
    assert rejected_decision.should_persist is False

    candidate = make_memory("candidate", "用户可能偏好详细报告。").model_dump()
    low_confidence = extract_memory_candidates("我的偏好是可能需要详细报告。")[0]
    low_confidence.confidence = 0.5
    decision = decide_memory_policy(low_confidence)

    assert candidate["memory_type"] == "preference"
    assert decision.should_persist is True
    assert decision.status == "pending"


@pytest.mark.asyncio
async def test_memory_writer_deduplicates_repeated_preferences() -> None:
    store = InMemoryMemoryStore()
    writer = MemoryWriter(store)  # type: ignore[arg-type]

    first = await writer.write_from_user_message_with_report(
        None,  # type: ignore[arg-type]
        user_id="user-1",
        session_id="session-1",
        content="记住：我喜欢简洁回答。",
    )
    second = await writer.write_from_user_message_with_report(
        None,  # type: ignore[arg-type]
        user_id="user-1",
        session_id="session-1",
        content="记住：我喜欢简洁回答。",
    )

    memories = await store.list_memories(None, user_id="user-1", memory_type="preference", status=None)

    assert len(memories) == 1
    assert len(first.saved_memory_ids) == 1
    assert second.merged_memory_ids == first.saved_memory_ids


def test_context_policy_routes_memory_types() -> None:
    recent = context_policy.decide("我刚才询问了什么问题？", default_top_k=3)
    preference = context_policy.decide("我的回答偏好是什么？", default_top_k=3)
    task = context_policy.decide("继续刚才的诊断", default_top_k=3)

    assert recent.intent == "recent_recall"
    assert recent.memory_types == ["episodic"]
    assert preference.memory_types == ["preference", "constraint"]
    assert task.use_task_state is True
