from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import RagEvalCase, RagEvalResult, RagEvalRun, Task
from backend.app.services.task_events import write_task_event, write_task_log
from backend.app.services.vector_store import search_knowledge_base


def utc_now() -> datetime:
    return datetime.now(UTC)


def serialize_source(item) -> dict:
    return {
        "chunk_id": item.chunk_id,
        "document_id": item.document_id,
        "file_name": item.file_name,
        "content": item.content,
        "score": item.score,
        "metadata": item.metadata,
    }


def simple_answer_from_sources(sources: list[dict], should_answer: bool) -> str:
    if not sources:
        return "无法从当前知识库确认。"
    if not should_answer:
        return "当前知识库没有足够依据回答该问题。"
    snippets = [source["content"].strip() for source in sources[:2] if source.get("content")]
    return "\n\n".join(snippets)[:2000] or "无法从当前知识库确认。"


def keyword_hit_rate(expected_answer: str | None, answer: str | None) -> float:
    if not expected_answer:
        return 1.0
    if not answer:
        return 0.0
    keywords = [item.strip() for item in expected_answer.replace("，", ",").split(",") if item.strip()]
    if not keywords:
        keywords = [item for item in expected_answer.split() if item]
    if not keywords:
        return 1.0
    hit_count = sum(1 for keyword in keywords if keyword.lower() in answer.lower())
    return round(hit_count / len(keywords), 4)


def source_hit(expected_sources: list[str], sources: list[dict]) -> bool:
    if not expected_sources:
        return True
    haystack = " ".join(
        str(value).lower()
        for source in sources
        for value in (
            source.get("file_name"),
            source.get("document_id"),
            source.get("metadata", {}).get("source_key"),
        )
        if value
    )
    return any(expected.lower() in haystack for expected in expected_sources)


async def run_rag_evaluation(db: AsyncSession, *, run_id: str, task_id: str) -> None:
    run = await db.get(RagEvalRun, run_id)
    task = await db.get(Task, task_id)
    if run is None or task is None:
        return

    run.status = "running"
    task.status = "running"
    task.progress = 5
    task.started_at = utc_now()
    await write_task_event(
        db,
        source="task",
        task_id=task.id,
        event_type="worker_start",
        title="开始 RAG 评测",
        detail={"run_id": run_id, "eval_set_id": run.eval_set_id},
    )
    await db.flush()

    try:
        await db.execute(delete(RagEvalResult).where(RagEvalResult.run_id == run.id))
        cases_result = await db.execute(
            select(RagEvalCase).where(RagEvalCase.eval_set_id == run.eval_set_id).order_by(RagEvalCase.created_at.asc())
        )
        cases = list(cases_result.scalars().all())
        total = len(cases)
        if total == 0:
            raise ValueError("评测集没有问题")

        top_k = int(task.payload.get("top_k") or 5)
        passed_count = 0
        source_hit_count = 0
        no_answer_pass_count = 0
        answer_hit_rates: list[float] = []
        avg_scores: list[float] = []

        for index, case in enumerate(cases, 1):
            search_results = await search_knowledge_base(
                db,
                knowledge_base_id=run.knowledge_base_id,
                query=case.question,
                top_k=top_k,
            )
            sources = [serialize_source(item) for item in search_results]
            answer = simple_answer_from_sources(sources, case.should_answer)
            has_source_hit = source_hit(case.expected_sources, sources)
            answer_hit = keyword_hit_rate(case.expected_answer, answer)
            no_answer_pass = (not case.should_answer and not sources) or case.should_answer
            scores = [float(source.get("score") or 0) for source in sources]
            avg_score = round(sum(scores) / len(scores), 6) if scores else 0.0

            passed = has_source_hit and answer_hit > 0 and no_answer_pass
            if passed:
                passed_count += 1
            if has_source_hit:
                source_hit_count += 1
            if no_answer_pass:
                no_answer_pass_count += 1
            answer_hit_rates.append(answer_hit)
            avg_scores.append(avg_score)

            db.add(
                RagEvalResult(
                    run_id=run.id,
                    case_id=case.id,
                    question=case.question,
                    retrieved_sources=sources,
                    answer=answer,
                    metrics={
                        "source_hit": has_source_hit,
                        "answer_keyword_hit_rate": answer_hit,
                        "no_answer_pass": no_answer_pass,
                        "avg_score": avg_score,
                    },
                    passed=passed,
                )
            )
            task.progress = min(95, 5 + int(index / total * 85))
            await db.flush()

        metrics = {
            "case_count": total,
            "pass_rate": round(passed_count / total, 4),
            "citation_hit_rate": round(source_hit_count / total, 4),
            "no_answer_rejection_rate": round(no_answer_pass_count / total, 4),
            "answer_keyword_hit_rate": round(sum(answer_hit_rates) / total, 4),
            "average_retrieval_score": round(sum(avg_scores) / total, 6),
        }
        run.status = "success"
        run.metrics = metrics
        run.completed_at = utc_now()
        task.status = "success"
        task.progress = 100
        task.result = metrics
        task.completed_at = utc_now()
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="worker_done",
            title="RAG 评测完成",
            detail=metrics,
        )
    except Exception as exc:
        run.status = "failed"
        run.metrics = {"error": str(exc)}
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
            title="RAG 评测失败",
            message=str(exc),
        )
        await write_task_log(
            db,
            source="task",
            task_id=task.id,
            level="error",
            message=str(exc),
            detail={"run_id": run_id},
        )
