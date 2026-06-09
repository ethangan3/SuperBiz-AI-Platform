from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import (
    Agent,
    AgentEvalCase,
    AgentEvalResult,
    AgentEvalRun,
    AgentKnowledgeBase,
    KnowledgeBase,
    Task,
)
from backend.app.services.task_events import write_task_event, write_task_log
from backend.app.services.vector_store import search_knowledge_base


def utc_now() -> datetime:
    return datetime.now(UTC)


def serialize_source(item) -> dict[str, Any]:
    """Convert a knowledge search result into a JSON-friendly source item."""
    return {
        "chunk_id": item.chunk_id,
        "document_id": item.document_id,
        "file_name": item.file_name,
        "content": item.content,
        "score": item.score,
        "metadata": item.metadata,
    }


def simple_answer_from_sources(sources: list[dict[str, Any]]) -> str:
    """Build a deterministic answer preview for rule-based Agent evaluation."""
    if not sources:
        return "No grounded answer was found in the bound knowledge bases."
    snippets = [source["content"].strip() for source in sources[:3] if source.get("content")]
    return "\n\n".join(snippets)[:2000] or "No grounded answer was found in the bound knowledge bases."


def expected_keywords(expected_output: str | None) -> list[str]:
    """Extract lightweight keywords from an expected output string."""
    if not expected_output:
        return []
    normalized = expected_output
    for separator in ("，", "；", ";", "\n", "、"):
        normalized = normalized.replace(separator, ",")
    keywords = [item.strip() for item in normalized.split(",") if item.strip()]
    if keywords:
        return keywords
    return [item.strip() for item in expected_output.split() if item.strip()]


def keyword_hit_rate(expected_output: str | None, answer: str | None) -> float:
    """Return the share of expected keywords present in the generated answer."""
    keywords = expected_keywords(expected_output)
    if not keywords:
        return 1.0
    if not answer:
        return 0.0
    answer_lower = answer.lower()
    hit_count = sum(1 for keyword in keywords if keyword.lower() in answer_lower)
    return round(hit_count / len(keywords), 4)


def source_hit(expected_sources: list[str], sources: list[dict[str, Any]]) -> bool:
    """Check whether any expected source marker appears in retrieved sources."""
    if not expected_sources:
        return True
    haystack = " ".join(
        str(value).lower()
        for source in sources
        for value in (
            source.get("file_name"),
            source.get("document_id"),
            source.get("chunk_id"),
            source.get("metadata", {}).get("source_key"),
        )
        if value
    )
    return any(expected.lower() in haystack for expected in expected_sources)


def score_agent_eval_case(
    *,
    eval_case: AgentEvalCase,
    answer: str,
    sources: list[dict[str, Any]],
    tool_calls: list[dict[str, Any]],
) -> tuple[bool, float, str, dict[str, Any]]:
    """Score one Agent eval case with deterministic rule metrics."""
    answer_hit = keyword_hit_rate(eval_case.expected_output, answer)
    has_source_hit = source_hit(eval_case.expected_sources, sources)
    tool_expectation_met = bool(tool_calls) if eval_case.should_call_tools else True
    grounded_answer = bool(sources)
    score = round(
        0.45 * answer_hit
        + 0.30 * (1.0 if has_source_hit else 0.0)
        + 0.15 * (1.0 if tool_expectation_met else 0.0)
        + 0.10 * (1.0 if grounded_answer else 0.0),
        4,
    )
    passed = score >= 0.7 and has_source_hit and tool_expectation_met
    reason_parts = [
        f"keyword_hit_rate={answer_hit}",
        f"source_hit={has_source_hit}",
        f"tool_expectation_met={tool_expectation_met}",
        f"grounded_answer={grounded_answer}",
    ]
    metrics = {
        "answer_keyword_hit_rate": answer_hit,
        "source_hit": has_source_hit,
        "tool_expectation_met": tool_expectation_met,
        "grounded_answer": grounded_answer,
        "source_count": len(sources),
        "tool_call_count": len(tool_calls),
    }
    return passed, score, ", ".join(reason_parts), metrics


async def get_agent_knowledge_base_ids(db: AsyncSession, agent_id: str) -> list[str]:
    """Return the knowledge bases used by an Agent evaluation run."""
    bound_result = await db.execute(
        select(AgentKnowledgeBase.knowledge_base_id).where(AgentKnowledgeBase.agent_id == agent_id)
    )
    bound_ids = list(bound_result.scalars().all())
    if bound_ids:
        return bound_ids

    all_result = await db.execute(select(KnowledgeBase.id).order_by(KnowledgeBase.updated_at.desc()))
    return list(all_result.scalars().all())


async def search_agent_sources(
    db: AsyncSession,
    *,
    agent_id: str,
    query: str,
    top_k: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Search knowledge bases for a case and return sources plus tool-call metadata."""
    knowledge_base_ids = await get_agent_knowledge_base_ids(db, agent_id)
    collected: list[dict[str, Any]] = []
    tool_calls: list[dict[str, Any]] = []
    for knowledge_base_id in knowledge_base_ids:
        results = await search_knowledge_base(
            db,
            knowledge_base_id=knowledge_base_id,
            query=query,
            top_k=top_k,
        )
        sources = [serialize_source(item) for item in results]
        collected.extend(sources)
        tool_calls.append(
            {
                "name": "knowledge_retrieve",
                "knowledge_base_id": knowledge_base_id,
                "status": "success",
                "source_count": len(sources),
            }
        )

    collected.sort(key=lambda item: float(item.get("score") or 0), reverse=True)
    return collected[:top_k], tool_calls


async def run_agent_evaluation(db: AsyncSession, *, run_id: str, task_id: str) -> None:
    """Execute an Agent evaluation run and persist rule-based results."""
    run = await db.get(AgentEvalRun, run_id)
    task = await db.get(Task, task_id)
    if run is None or task is None:
        return

    agent = await db.get(Agent, run.agent_id)
    if agent is None:
        run.status = "failed"
        run.summary = {"error": "Agent not found"}
        run.completed_at = utc_now()
        task.status = "failed"
        task.progress = 100
        task.error_message = "Agent not found"
        task.completed_at = utc_now()
        return

    run.status = "running"
    run.started_at = utc_now()
    task.status = "running"
    task.progress = 5
    task.started_at = utc_now()
    await write_task_event(
        db,
        source="task",
        task_id=task.id,
        event_type="worker_start",
        title="Agent evaluation started",
        detail={"run_id": run.id, "eval_set_id": run.eval_set_id, "agent_id": run.agent_id},
    )
    await db.flush()

    try:
        await db.execute(delete(AgentEvalResult).where(AgentEvalResult.run_id == run.id))
        cases_result = await db.execute(
            select(AgentEvalCase)
            .where(AgentEvalCase.eval_set_id == run.eval_set_id)
            .order_by(AgentEvalCase.created_at.asc())
        )
        cases = list(cases_result.scalars().all())
        total = len(cases)
        if total == 0:
            raise ValueError("Agent eval set has no cases")

        top_k = int(task.payload.get("top_k") or 5)
        passed_count = 0
        source_hit_count = 0
        tool_expectation_count = 0
        scores: list[float] = []

        for index, eval_case in enumerate(cases, 1):
            sources, tool_calls = await search_agent_sources(
                db,
                agent_id=run.agent_id,
                query=eval_case.input,
                top_k=top_k,
            )
            answer = simple_answer_from_sources(sources)
            passed, score, reason, metrics = score_agent_eval_case(
                eval_case=eval_case,
                answer=answer,
                sources=sources,
                tool_calls=tool_calls,
            )
            if passed:
                passed_count += 1
            if metrics["source_hit"]:
                source_hit_count += 1
            if metrics["tool_expectation_met"]:
                tool_expectation_count += 1
            scores.append(score)

            db.add(
                AgentEvalResult(
                    run_id=run.id,
                    case_id=eval_case.id,
                    actual_output=answer,
                    sources=sources,
                    tool_calls=tool_calls,
                    passed=passed,
                    score=score,
                    reason=reason,
                    metrics=metrics,
                )
            )
            task.progress = min(95, 5 + int(index / total * 85))
            await db.flush()

        summary = {
            "case_count": total,
            "pass_rate": round(passed_count / total, 4),
            "source_hit_rate": round(source_hit_count / total, 4),
            "tool_call_pass_rate": round(tool_expectation_count / total, 4),
            "average_score": round(sum(scores) / total, 4),
        }
        run.status = "success"
        run.summary = summary
        run.score = summary["average_score"]
        run.completed_at = utc_now()
        task.status = "success"
        task.progress = 100
        task.result = summary
        task.completed_at = utc_now()
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="worker_done",
            title="Agent evaluation completed",
            detail=summary,
        )
    except Exception as exc:
        run.status = "failed"
        run.summary = {"error": str(exc)}
        run.completed_at = utc_now()
        task.status = "failed"
        task.progress = 100
        task.error_message = str(exc)
        task.completed_at = utc_now()
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="worker_failed",
            level="error",
            title="Agent evaluation failed",
            message=str(exc),
        )
        await write_task_log(
            db,
            source="task",
            task_id=task.id,
            level="error",
            message=str(exc),
            detail={"run_id": run_id, "agent_id": run.agent_id},
        )
